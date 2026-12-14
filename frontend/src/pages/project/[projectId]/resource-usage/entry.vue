<script setup lang="ts">
/**
 * 资源使用量 - 录入（手动/日报统一入口）
 *
 * - 顶部工具栏：使用日期筛选 + 从日报/Excel 导入
 * - 统一「活动数据列表」（UsageEntrySummary）：已保存记录 ∪ 待提交日报批次；
 *   新增/编辑在弹窗内维护使用日期（默认今天），导入不做校验拦截，立即写入后端
 * - 当日工序进度（可选）+ 一键「计算」（提交待提交日报批次并刷新统计）
 *
 * 「碳排放计算结果」三个统计卡与列表列口径一致：
 * - 日期筛选默认为空（不选日期 = 展示全部日期的记录）
 * - 计划碳排 = 计划活动数据列表「碳排放量」列之和（当前筛选日期内已保存计划记录）
 * - 进度碳排 = 实际活动数据列表「碳排放量」列之和（当前筛选日期内已保存实际记录
 *   + 待提交日报批次条目）
 * - 碳排放指标 = 项目信息「施工阶段碳排放总量指标」
 * 碳排放量 = 用量 × 碳排放因子 / 1000。
 */
import { computed, ref, watch } from 'vue'
import { useQuery, useQueryCache } from '@pinia/colada'
import UsageEntrySummary from '@/components/resource-usage/UsageEntrySummary.vue'
import { useResourceUsagesByDate } from '@/composables/useResourceUsageApi'
import { useProjectContext } from '@/composables/useProjectContext'
import { useProjectStorage } from '@/composables/useProjectStorage'
import { useUsageDateType } from '@/composables/useUsageDateType'
import { useDailyReportStoreV2 } from '@/stores/report'
import { useScheduleApi } from '@/composables/useScheduleApi'
import { useStructureApi } from '@/composables/useStructureApi'
import { useToast } from '@/composables/useToast'
import { FETCH_ALL_PAGE_SIZE } from '@/constants/pagination'
import { listResourcesQuery, listResourceUsagesQueryKey } from '@/client/@pinia/colada.gen'
import type { UsageType } from '@/client/types.gen'
import { ApiError, formatHttpError } from '@/utils/error'

import StatCard from '@/components/common/StatCard.vue'
import { useProjectApi } from '@/composables/useProjectApi'

definePage({
  meta: {
    title: '录入',
    description: '手动/日报统一录入入口',
    icon: 'edit_note',
    showInNav: false,
    parentName: '/project/[projectId]/resource-usage',
    navOrder: 2,
  },
})

/**
 * 固定口径（计划/实际数据录入两个菜单入口共用本页）：
 * - null（直接访问本路由）→ 保持原行为：按日期自动推断 + 可强制切换
 * - 'PLANNED' / 'ACTUAL' → 入口页固定口径，隐藏强制切换
 */
const { pinnedType = null } = defineProps<{
  pinnedType?: 'PLANNED' | 'ACTUAL' | null
}>()

const { currentProjectId } = useProjectContext()

// 共享日期 + 用量类型推断（手动与日报共用）
const { usageDate, effectiveUsageType: inferredType } = useUsageDateType()

// 生效口径：入口固定时优先生效，否则用推断结果
const effectiveUsageType = computed(() => pinnedType ?? inferredType.value)

// 提交结果错误信息
const submitErrorMessage = ref('')
const submitting = ref(false)

// ─── 列表数据源：当日 + 生效口径的已保存记录（组件内导入/增删改后自动刷新） ──
const { records: existingRecords, refresh: refreshExisting } = useResourceUsagesByDate(
  usageDate,
  effectiveUsageType,
)

// 当用户切换日期时，重新拉取当日已有记录
watch(usageDate, () => {
  refreshExisting()
})

// ─── 日报批次（待提交） ────────────────────────────────────
const reportStore = useDailyReportStoreV2()
const hasPendingReportBatch = computed(
  () => !!reportStore.batchId && reportStore.resourceUsages.length > 0,
)
/** 本批被跳过的资源条数（未匹配或人工忽略），提交前需显式确认 */
const skippedCount = computed(
  () => reportStore.mappingDecision.filter((item) => item.action === 'SKIP').length,
)
/** 「我确认跳过未匹配资源」勾选；换批次时重置 */
const skipAcknowledged = ref(false)
watch(
  () => reportStore.batchId,
  () => {
    skipAcknowledged.value = false
  },
)

// ─── 左侧施工工序树：项目 → 区块（默认收起） → 工序 ──────────
const { tasks: scheduleTasks } = useScheduleApi()
const { blocks, buildings } = useStructureApi()
/** 勾选的工序 ID 集合（默认全选项目下全部工序，支持部分取消） */
const selectedTaskIds = ref<number[]>([])
const selectedTaskSet = computed(() => new Set(selectedTaskIds.value))
const allTaskIds = computed(() => scheduleTasks.value.map((t) => t.id))
const hasInteracted = ref(false)

const isAllTasksChecked = computed(
  () =>
    allTaskIds.value.length > 0 &&
    allTaskIds.value.every((id) => selectedTaskSet.value.has(id)),
)
const isProjectIndeterminate = computed(
  () => selectedTaskIds.value.length > 0 && !isAllTasksChecked.value,
)

function toggleProjectSelection() {
  hasInteracted.value = true
  selectedTaskIds.value = isAllTasksChecked.value ? [] : [...allTaskIds.value]
}

function selectAllTasks() {
  hasInteracted.value = true
  selectedTaskIds.value = [...allTaskIds.value]
}

function toggleTask(id: number) {
  hasInteracted.value = true
  const next = new Set(selectedTaskIds.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  selectedTaskIds.value = Array.from(next)
}

/** 区块勾选状态：全部勾选 / 部分勾选 / 未勾选 */
function blockCheckState(list: TaskItem[]): 'all' | 'some' | 'none' {
  if (list.length === 0) return 'none'
  const hit = list.filter((t) => selectedTaskSet.value.has(t.id)).length
  if (hit === 0) return 'none'
  return hit === list.length ? 'all' : 'some'
}

function toggleBlockSelection(list: TaskItem[]) {
  hasInteracted.value = true
  const next = new Set(selectedTaskIds.value)
  const allChecked = list.length > 0 && list.every((t) => next.has(t.id))
  for (const t of list) {
    if (allChecked) next.delete(t.id)
    else next.add(t.id)
  }
  selectedTaskIds.value = Array.from(next)
}

type TaskItem = (typeof scheduleTasks.value)[number]
type RootNavItem =
  | { kind: 'block'; key: number; name: string; tasks: TaskItem[] }
  | { kind: 'task'; key: string; name: string; task: TaskItem }

const projectExpanded = ref(true)
/** 当前展开的区块（默认 null = 全部区块收起） */
const expandedBlockKey = ref<number | null>(null)
const nameCollator = new Intl.Collator('zh-CN', { numeric: true, sensitivity: 'base' })

const validBlockIds = computed(() => new Set(blocks.value.map((b) => b.id)))

function taskBlockIds(task: TaskItem): number[] {
  const valid = validBlockIds.value
  // 过滤已删除/不属于当前项目的无效区块 ID，避免工序在树上丢失
  const direct = (task.blockIds ?? []).filter((id) => valid.has(id))
  if (direct.length > 0) return direct
  if (task.buildingId != null) {
    const bid = buildings.value.find((b) => b.id === task.buildingId)?.blockId
    return bid != null && valid.has(bid) ? [bid] : []
  }
  return []
}

function matchesTask(task: TaskItem, kw: string): boolean {
  return (
    (task.name ?? '').toLowerCase().includes(kw) ||
    (task.code ?? '').toLowerCase().includes(kw)
  )
}

function toggleProject() {
  projectExpanded.value = !projectExpanded.value
}

function toggleBlock(key: number) {
  expandedBlockKey.value = expandedBlockKey.value === key ? null : key
}

function isBlockExpanded(key: number): boolean {
  // 搜索时自动展开所有命中的区块
  return taskSearch.value.trim() !== '' || expandedBlockKey.value === key
}

// ─── 搜索框 + 根节点前端分页（默认 15 项/页，区块与未关联工序平级） ───
const BLOCK_PAGE_SIZE = 15
const taskSearch = ref('')
const blockPage = ref(1)

/** 未关联区块的项目级工序优先展示在项目根节点下，其后为按名称升序的区块列表 */
const visibleBlockItems = computed<RootNavItem[]>(() => {
  const kw = taskSearch.value.trim().toLowerCase()
  const blockNodes: RootNavItem[] = blocks.value
    .map((b) => ({
      kind: 'block' as const,
      key: b.id,
      name: b.name,
      tasks: scheduleTasks.value
        .filter((t) => taskBlockIds(t).includes(b.id))
        .filter((t) => !kw || matchesTask(t, kw))
        .sort((a, b) => (a.sortOrder ?? 0) - (b.sortOrder ?? 0) || a.id - b.id),
    }))
    .filter((b) => !kw || b.tasks.length > 0)
    .sort((a, b) => nameCollator.compare(a.name, b.name))

  const looseTaskNodes: RootNavItem[] = scheduleTasks.value
    .filter((t) => taskBlockIds(t).length === 0)
    .filter((t) => !kw || matchesTask(t, kw))
    .sort((a, b) => nameCollator.compare(a.name, b.name))
    .map((t) => ({ kind: 'task' as const, key: `task-${t.id}`, name: t.name, task: t }))

  return [...looseTaskNodes, ...blockNodes]
})

const blockTotal = computed(() => visibleBlockItems.value.length)
const blockPages = computed(() => Math.max(1, Math.ceil(blockTotal.value / BLOCK_PAGE_SIZE)))
watch(blockPages, (p) => {
  if (blockPage.value > p) blockPage.value = p
})
watch(taskSearch, () => {
  blockPage.value = 1
  if (taskSearch.value.trim()) projectExpanded.value = true
})
watch(
  () => currentProjectId.value,
  () => {
    // 切换项目时清空勾选（默认不勾选任何工序）
    selectedTaskIds.value = []
    expandedBlockKey.value = null
    taskSearch.value = ''
  },
)

const pagedBlockItems = computed(() => {
  const start = (blockPage.value - 1) * BLOCK_PAGE_SIZE
  return visibleBlockItems.value.slice(start, start + BLOCK_PAGE_SIZE)
})
const blockPageNumbers = computed(() => {
  const total = blockPages.value
  const cur = blockPage.value
  const window = 5
  let start = Math.max(1, cur - Math.floor(window / 2))
  const end = Math.min(total, start + window - 1)
  start = Math.max(1, end - window + 1)
  return Array.from({ length: end - start + 1 }, (_, i) => start + i)
})

/** 每个工序当日已有记录数（含待提交日报条目），用于侧栏计数徽标 */
const taskDayCounts = computed<Record<number, number>>(() => {
  const counts: Record<number, number> = {}
  for (const r of existingRecords.value) {
    counts[r.taskId] = (counts[r.taskId] ?? 0) + 1
  }
  for (const u of reportStore.resourceUsages) {
    counts[u.taskId] = (counts[u.taskId] ?? 0) + 1
  }
  return counts
})

// ─── 碳排放计算结果（与列表「碳排放量」列同口径求和） ─────────
const { project } = useProjectApi()

/** 资源因子映射（碳排放量 = 用量 × 因子 / 1000） */
const { state: statResourcesState } = useQuery(() =>
  listResourcesQuery({
    path: { project_id: currentProjectId.value! },
    query: { per_page: FETCH_ALL_PAGE_SIZE },
  }),
)
const factorById = computed(() => {
  const m = new Map<number, number>()
  for (const r of statResourcesState.value?.data?.items ?? []) m.set(r.id, r.carbonFactor)
  return m
})
const factorByName = computed(() => {
  const m = new Map<string, number>()
  for (const r of statResourcesState.value?.data?.items ?? []) {
    m.set(r.name, r.carbonFactor)
    m.set(r.name.trim(), r.carbonFactor)
  }
  return m
})

/** 当日指定口径的已保存记录碳排放量之和（t） */
function useDayEmission(usageType: UsageType) {
  const { records } = useResourceUsagesByDate(usageDate, ref<UsageType>(usageType))
  return computed(
    () =>
      records.value.reduce((s, r) => s + r.quantity * (factorById.value.get(r.resourceId) ?? 0), 0) /
      1000,
  )
}

/** 计划碳排 = 计划活动数据列表「碳排放量」列之和（当日已保存计划记录） */
const plannedEmissionT = useDayEmission('PLANNED')
/** 进度碳排 = 实际活动数据列表「碳排放量」列之和（当日已保存实际记录 + 待提交日报批次） */
const actualSavedEmissionT = useDayEmission('ACTUAL')
const pendingDailyEmissionT = computed(
  () =>
    Array.from(reportStore.allocatedResourceQuantities.entries()).reduce(
      (sum, [, resourceQuantities]) =>
        sum +
        Object.entries(resourceQuantities).reduce(
          (s, [name, qty]) => s + qty * (factorByName.value.get(name) ?? 0),
          0,
        ),
      0,
    ) / 1000,
)
const actualEmissionT = computed(() => actualSavedEmissionT.value + pendingDailyEmissionT.value)
/** 碳排放指标 = 项目信息「施工阶段碳排放总量指标」 */
const emissionLimitT = computed(() => project.value?.construction_carbon_emission_limit ?? null)

/** 统计卡数值格式化（千分位 + 1 位小数） */
function fmtNum(v: number): string {
  return v.toLocaleString('zh-CN', { maximumFractionDigits: 1 })
}

// ─── 统一提交：计算（提交待提交日报批次并刷新统计） ─────────
const { notifySuccess, notifyError } = useToast()
const queryCache = useQueryCache()

// 上次计算时间（按项目持久化）
const lastCalcAt = useProjectStorage<string>('resource-usage:last-calc-at', '')
const lastCalcText = computed(() => {
  if (!lastCalcAt.value) return '尚未计算'
  const d = new Date(lastCalcAt.value)
  return Number.isNaN(d.getTime())
    ? '尚未计算'
    : d.toLocaleString('zh-CN', { hour12: false })
})

async function handleCompleteDay() {
  // 按钮保持可点击：提交中重复点击直接忽略（不通过禁用表达）
  if (submitting.value) return
  submitErrorMessage.value = ''
  if (!hasPendingReportBatch.value) {
    notifyError({ title: '没有可提交的内容', description: '请先导入日报补充待提交批次' })
    return
  }
  // 后端只允许 ALLOCATING 阶段提交；未完成分配时提前给出可操作提示，
  // 避免直接把 400 抛给用户（例如只解析未分配就切回本页）。
  if (reportStore.currentPhase !== 'ALLOCATING') {
    notifyError({
      title: '日报批次尚未完成分配',
      description: '请在「日报 → 分配工序」完成资源分配后，再回到本页计算',
    })
    return
  }
  if (skippedCount.value > 0 && !skipAcknowledged.value) {
    notifyError({
      title: '请先确认跳过项',
      description: `本批有 ${skippedCount.value} 项未匹配资源不会写入，请勾选确认后再计算`,
    })
    return
  }

  submitting.value = true
  try {
    await reportStore.submitReport()
    lastCalcAt.value = new Date().toISOString()
    notifySuccess({ title: '计算完成', description: '已提交日报 1 批' })
    reportStore.reset()
    // 日报落库后刷新列表/统计缓存
    await queryCache.invalidateQueries({
      key: listResourceUsagesQueryKey({
        path: { project_id: currentProjectId.value! },
      }),
    })
  } catch (e) {
    const err = e as ApiError
    submitErrorMessage.value =
      err?.status === 409
        ? `日报提交失败：${formatHttpError(err, '与现有记录冲突')}`
        : `日报提交失败：${formatHttpError(err, '未知错误')}`
    notifyError({ title: '提交失败', description: submitErrorMessage.value })
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <!-- 设计稿布局：左侧工序侧栏 + 右侧录入区（高度约束在视口内，默认比例整页不滚动） -->
  <div class="grid grid-cols-1 lg:grid-cols-[230px_1fr] gap-4 items-stretch lg:h-[calc(100vh-138px)] lg:min-h-[520px]">
    <!-- 左：施工工序（项目 → 区块[默认收起] → 工序 三级树 + 搜索 + 分页） -->
    <aside class="panel p-0 h-full flex flex-col">
      <div class="px-4 pt-3 pb-2">
        <h3 class="section-title m-0">施工工序</h3>
        <label class="input input-sm mt-2 flex items-center gap-1.5 w-full">
          <span class="material-symbols-outlined icon-xs opacity-50" aria-hidden="true">search</span>
          <input
            v-model="taskSearch"
            type="text"
            class="grow min-w-0"
            placeholder="搜索工序名称 / 编码"
            aria-label="搜索工序"
          />
          <button
            v-if="taskSearch"
            type="button"
            class="material-symbols-outlined icon-xs cursor-pointer hover:text-error shrink-0"
            aria-label="清除搜索"
            @click="taskSearch = ''"
          >
            close
          </button>
        </label>
      </div>

      <!-- 三级树：项目 → 区块 → 工序 -->
      <div class="p-2 pt-0 flex flex-col gap-0.5 flex-1 min-h-0 overflow-auto">
        <!-- 第 1 级：项目（复选框默认全选全部工序，支持部分取消；箭头展开/收起区块） -->
        <div class="process-item" :class="{ active: isAllTasksChecked }">
          <button
            type="button"
            class="tree-toggle"
            :aria-label="projectExpanded ? '收起项目区块' : '展开项目区块'"
            @click.stop="toggleProject"
          >
            <span class="material-symbols-outlined icon-xs">
              {{ projectExpanded ? 'expand_more' : 'chevron_right' }}
            </span>
          </button>
          <input
            type="checkbox"
            class="checkbox checkbox-sm shrink-0"
            :checked="isAllTasksChecked"
            :indeterminate="isProjectIndeterminate"
            aria-label="选择项目下全部工序"
            @change="toggleProjectSelection"
          />
          <button type="button" class="truncate flex-1 text-left" @click="selectAllTasks">
            项目（全部）
          </button>
          <span class="pc">{{ scheduleTasks.length }}</span>
        </div>

        <!-- 第 2 级：区块（默认收起，点击展开；复选框批量勾选区块下工序）与未关联区块的平级工序 -->
        <template v-if="projectExpanded">
          <template v-for="b in pagedBlockItems" :key="b.key">
            <template v-if="b.kind === 'block'">
              <div
                class="process-item sub block-node"
                :class="{ expanded: isBlockExpanded(b.key) }"
                role="button"
                tabindex="0"
                @click="toggleBlock(b.key)"
                @keydown.enter="toggleBlock(b.key)"
              >
                <button
                  type="button"
                  class="tree-toggle"
                  :aria-label="isBlockExpanded(b.key) ? `收起 ${b.name}` : `展开 ${b.name}`"
                  @click.stop="toggleBlock(b.key)"
                >
                  <span class="material-symbols-outlined icon-xs">
                    {{ isBlockExpanded(b.key) ? 'expand_more' : 'chevron_right' }}
                  </span>
                </button>
                <input
                  type="checkbox"
                  class="checkbox checkbox-sm shrink-0"
                  :checked="blockCheckState(b.tasks) === 'all'"
                  :indeterminate="blockCheckState(b.tasks) === 'some'"
                  :aria-label="`选择区块 ${b.name} 的全部工序`"
                  @click.stop
                  @change="toggleBlockSelection(b.tasks)"
                />
                <span class="truncate flex-1 text-left">{{ b.name }}</span>
                <span class="pc">{{ b.tasks.length }}</span>
              </div>

              <!-- 第 3 级：区块下的工序（复选多选） -->
              <div v-if="isBlockExpanded(b.key)" class="flex flex-col gap-0.5">
                <label
                  v-for="t in b.tasks"
                  :key="t.id"
                  class="process-item task-node cursor-pointer"
                  :class="{ active: selectedTaskSet.has(t.id) }"
                >
                  <input
                    type="checkbox"
                    class="checkbox checkbox-sm shrink-0"
                    :checked="selectedTaskSet.has(t.id)"
                    :aria-label="`选择工序 ${t.name}`"
                    @change="toggleTask(t.id)"
                  />
                  <span class="truncate flex-1">{{ t.name }}</span>
                  <span class="pc">{{ taskDayCounts[t.id] ?? 0 }}</span>
                </label>
                <p v-if="b.tasks.length === 0" class="text-xs text-fg-subtle pl-9 py-1">
                  暂无工序
                </p>
              </div>
            </template>

            <!-- 未关联区块的工序：与区块平级展示（同宽占位对齐缩进，复选多选） -->
            <label
              v-else
              class="process-item sub cursor-pointer"
              :class="{ active: selectedTaskSet.has(b.task.id) }"
            >
              <span class="tree-toggle invisible" aria-hidden="true" />
              <input
                type="checkbox"
                class="checkbox checkbox-sm shrink-0"
                :checked="selectedTaskSet.has(b.task.id)"
                :aria-label="`选择工序 ${b.task.name}`"
                @change="toggleTask(b.task.id)"
              />
              <span class="truncate flex-1">{{ b.task.name }}</span>
              <span class="pc">{{ taskDayCounts[b.task.id] ?? 0 }}</span>
            </label>
          </template>
        </template>

        <p v-if="blockTotal === 0" class="text-xs text-fg-subtle px-3 py-2">
          {{
            taskSearch.trim()
              ? '未找到匹配的工序'
              : '暂无工序，请先到「施工进度管理」添加'
          }}
        </p>
      </div>

      <!-- 底部分页器：按根节点（区块 + 未关联工序）分页，固定高度吸附卡片底部 -->
      <div
        class="px-2 py-2 mt-auto h-[4.25rem] flex flex-wrap items-center justify-center gap-2 text-xs text-fg-muted"
      >
        <span class="whitespace-nowrap">共 {{ blockTotal }} 项 · 第 {{ blockPage }}/{{ blockPages }} 页</span>
        <div v-if="blockPages > 1" class="flex items-center justify-center gap-1">
          <button
            type="button"
            class="btn btn-xs min-w-6"
            :disabled="blockPage <= 1"
            aria-label="上一页"
            @click="blockPage--"
          >
            ‹
          </button>
          <button
            v-for="p in blockPageNumbers"
            :key="p"
            type="button"
            class="btn btn-xs min-w-6"
            :class="{ 'btn-primary': p === blockPage }"
            @click="blockPage = p"
          >
            {{ p }}
          </button>
          <button
            type="button"
            class="btn btn-xs min-w-6"
            :disabled="blockPage >= blockPages"
            aria-label="下一页"
            @click="blockPage++"
          >
            ›
          </button>
        </div>
      </div>
    </aside>

    <!-- 右：录入内容（纵向 flex，计算按钮固定在列底部，与左侧工序卡底对齐） -->
    <div class="min-w-0 flex flex-col min-h-0">
  <!-- 活动数据列表卡片（占满剩余高度，表格内部滚动，分页固定卡片底部） -->
  <UsageEntrySummary
    v-model:usage-date="usageDate"
    class="flex-1 min-h-0"
    :usage-type="effectiveUsageType"
    :records="existingRecords"
    :selected-task-ids="selectedTaskIds"
  />

  <!-- 碳排放计算结果（左下：上次计算时间；右下：计算按钮） -->
  <div class="panel px-4 py-3 mt-3 compact-stats shrink-0">
    <h3 class="section-title !mb-2 text-sm">碳排放计算结果</h3>
    <div class="stat-row !mb-0 !gap-3">
      <StatCard
        label="碳排放指标"
        :value="fmtNum(emissionLimitT ?? 0)"
        unit="tCO₂e"
        icon="target"
        color="primary"
        size="sm"
      />
      <StatCard
        label="计划碳排"
        :value="fmtNum(plannedEmissionT)"
        unit="tCO₂e"
        icon="edit_calendar"
        color="warning"
        size="sm"
      />
      <StatCard
        label="进度碳排"
        :value="fmtNum(actualEmissionT)"
        unit="tCO₂e"
        icon="trending_up"
        color="success"
        size="sm"
      />
    </div>
    <!-- 底部行：左侧上次计算时间，右下角计算按钮 -->
    <div class="flex items-center justify-between gap-3 mt-2.5">
      <span class="text-xs text-fg-muted whitespace-nowrap">
        上次计算时间：<span class="font-num text-fg-subtle">{{ lastCalcText }}</span>
      </span>
      <div class="flex items-center gap-3">
        <label
          v-if="skippedCount > 0"
          class="flex items-center gap-1.5 text-xs text-fg-muted whitespace-nowrap"
        >
          <input v-model="skipAcknowledged" type="checkbox" class="checkbox checkbox-xs" />
          <span>确认跳过 {{ skippedCount }} 项未匹配资源</span>
        </label>
        <button class="btn btn-primary gap-1 px-6" @click="handleCompleteDay">
          <span v-if="submitting" class="loading loading-spinner loading-xs"></span>
          <span v-else class="material-symbols-outlined icon-xs">calculate</span>
          <span>{{ submitting ? '计算中...' : '计算' }}</span>
        </button>
      </div>
    </div>
  </div>

  <div v-if="submitErrorMessage" class="alert alert-error alert-sm mt-2 shrink-0" role="alert">
    <span class="material-symbols-outlined icon-sm">error</span>
    <span class="text-sm">{{ submitErrorMessage }}</span>
  </div>
    </div>
  </div>
</template>

<style scoped>
/* 侧栏树节点：宽度不足时不换行，文字省略号截断 */
.process-item {
  white-space: nowrap;
  min-width: 0;
}
.process-item .truncate {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* 底部碳排放统计卡紧凑化（去掉内层外框线，缩小图标与行高） */
.compact-stats :deep(.panel) {
  padding: 0.25rem 0.5rem;
  border: none;
  background: transparent;
  box-shadow: none;
  gap: 0.375rem;
}
.compact-stats :deep(.panel > div:first-child) {
  width: 1.5rem;
  height: 1.5rem;
  border-radius: 0.375rem;
}
.compact-stats :deep(.panel > div:first-child .material-symbols-outlined) {
  font-size: 1rem;
}

.tree-toggle {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 1rem;
  height: 1rem;
  margin-left: -0.375rem;
  border-radius: 0.25rem;
  color: var(--color-fg-subtle);
  cursor: pointer;
  flex-shrink: 0;
}
.tree-toggle:hover {
  background: var(--color-base-300);
  color: var(--color-base-content);
}
.block-node.expanded {
  color: var(--color-base-content);
  font-weight: 500;
}
.task-node {
  padding-left: 2.75rem;
}
</style>
