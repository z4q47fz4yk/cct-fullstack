<script setup lang="ts">
/**
 * UsageEntrySummary - 活动数据列表卡片（设计稿 view-entry-plan / view-entry-actual）
 *
 * 结构对齐 HTML 模板：标题行（标题 + 移除批次）、阶段 tab、工具行（模板下载/导入/新增/
 * 批量删除 + 类别筛选 + 日期筛选）、数据表格（复选框 / 阶段 / 类别 / 工序编码 / 资源名称 / 用量 /
 * 单位 / 单价 / 碳排放因子 / 成本 / 碳排放量 / 使用日期 / 操作，资源名称左对齐、其余居中）、底部分页。
 *
 * 数据行 = 已保存记录（当前筛选） ∪ 待提交日报批次条目；
 * 使用日期在新增/编辑弹窗内维护（未选筛选日期时默认今天）；
 * 导入不做校验拦截：未匹配工序/资源由后端按名称自动创建，同日重复数据直接保存。
 *
 * 日报 store（stores/report.ts）由本组件直接读取；已保存记录由父组件传入。
 */
import { computed, ref, watch, onBeforeUnmount } from 'vue'
import { useRouter } from 'vue-router'
import { onClickOutside } from '@vueuse/core'
import { useMutation, useQuery, useQueryCache } from '@pinia/colada'
import { useConfirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'
import { useScheduleApi } from '@/composables/useScheduleApi'
import { useDailyReportStoreV2 } from '@/stores/report'
import { useProjectContext } from '@/composables/useProjectContext'
import { FETCH_ALL_PAGE_SIZE } from '@/constants/pagination'
import {
  listResourcesQuery,
  listResourceUsagesQueryKey,
  listTasksQueryKey,
  parseDailyReportMutation,
  batchCreateResourceUsageMutation,
  updateResourceUsageMutation,
  deleteResourceUsageMutation,
} from '@/client/@pinia/colada.gen'
import type { ResourceUsageWithTagsResp, UsageType } from '@/client/types.gen'
import type { ResourceCategory } from '@/types/resource'
import { categoryConfigMap } from '@/types/resource'
import { fmtNumber } from '@/utils/format'
import { todayIsoLocal } from '@/utils/date'
import {
  isMonitorMaterialTemplate,
  parseMonitorMaterialTemplate,
  type MonitorUsageType,
} from '@/utils/monitorMaterialImport'
import {
  usageStageOf,
  usageSubCategoryOf,
  USAGE_STAGE_LABEL,
  USAGE_STAGE_BADGE_CLS,
  type UsageStage,
} from '@/utils/usageStage'
import SegmentControl from '@/components/common/SegmentControl.vue'
import DatePicker from '@/components/common/DatePicker.vue'
import ResourceUsageEntryForm from './ResourceUsageEntryForm.vue'

/** Excel 导入解析出的资源用量行（保存前结构；未匹配工序/资源由后端按名称自动创建） */
interface ImportedUsageRow {
  task_id?: number | null
  task_name?: string
  resource_id?: number | null
  resource_name?: string
  resource_unit?: string
  resource_unit_price?: number
  resource_carbon_factor?: number
  quantity: number
  usage_date?: string
  usage_type?: MonitorUsageType
}

/** 表格行：日报（待提交）或已保存记录 */
interface TableRow {
  /** 行 key（日报 = daily-taskId-resourceName；已保存 = usage-id） */
  key: string
  source: 'daily' | 'saved'
  /** 已保存记录 id（saved 专属，用于编辑/删除） */
  id?: number
  taskId: number
  /** 工序编码（未匹配时显示 “—”） */
  taskCode?: string
  /** 工序名称（用于 tooltip 展示） */
  taskName?: string
  resourceName: string
  /** 资源类别（人工 / 机械 / 运输 / 材料 / 其他；资源未匹配时为空） */
  category?: ResourceCategory
  /** 阶段细分「类别」（建材 / 用电 / 光伏 等；无规则命中时为空，回退资源类别） */
  subCategory?: string | null
  /** 阶段（建材生产 / 建材运输 / 施工建造 / 减碳措施） */
  stage: UsageStage
  unit?: string
  quantity: number
  /** 使用日期（YYYY-MM-DD） */
  usageDate: string
  /** 手动行 key（已保存记录的勾选/编辑标识） */
  rowKey?: string
  /** 以下经资源映射补充（缺失显示 “—”） */
  unitPrice?: number | null
  carbonFactor?: number | null
}

const usageDate = defineModel<string>('usageDate', { required: true })

const { usageType, selectedTaskIds = [], records } = defineProps<{
  /** 当前用量类型（决定列表标题与保存口径） */
  usageType: UsageType
  /** 左侧勾选的施工工序 ID 列表（空数组 = 全部工序；单选时作为日报导入目标） */
  selectedTaskIds?: number[]
  /** 当前日期 + 口径的已保存记录（列表数据源，父组件查询） */
  records: ResourceUsageWithTagsResp[]
}>()

const { confirmDanger } = useConfirm()
const { notifySuccess, notifyError } = useToast()
const store = useDailyReportStoreV2()
const { currentProjectId } = useProjectContext()
const queryCache = useQueryCache()

// 任务清单（监测材料模板导入按分部工程名匹配工序；表格展示工序编码）
const { tasks } = useScheduleApi()
const taskMap = computed(() => new Map(tasks.value.map((t) => [t.id, t])))
const { state: resourcesState, refresh: refreshResources } = useQuery(() =>
  listResourcesQuery({
    path: { project_id: currentProjectId.value! },
    query: { per_page: FETCH_ALL_PAGE_SIZE },
  }),
)
interface ResourceInfo {
  name: string
  unit: string
  category: ResourceCategory
  unitPrice: number
  carbonFactor: number
}
const resourceMap = computed<Map<number, ResourceInfo>>(() => {
  const m = new Map<number, ResourceInfo>()
  for (const r of resourcesState.value?.data?.items ?? []) {
    m.set(r.id, {
      name: r.name,
      unit: r.unit,
      category: r.category,
      unitPrice: r.unitPrice,
      carbonFactor: r.carbonFactor,
    })
  }
  return m
})
/** 按资源名反查（日报条目只有资源名，命中即可补齐单位/单价/因子）；key = 原始名与 trim 后名 */
const resourceIdByName = computed(() => {
  const m = new Map<string, number>()
  for (const [id, info] of resourceMap.value.entries()) {
    m.set(info.name, id)
    m.set(info.name.trim(), id)
  }
  return m
})
const resourceByName = computed(() => {
  const m = new Map<string, ResourceInfo>()
  for (const info of resourceMap.value.values()) m.set(info.name, info)
  return m
})

// ─── 立即保存：批量创建 / 更新 / 删除 ────────────────────────

const { mutateAsync: createBatch } = useMutation(batchCreateResourceUsageMutation())
const { mutateAsync: updateUsage } = useMutation(updateResourceUsageMutation())
const { mutateAsync: deleteUsage } = useMutation(deleteResourceUsageMutation())

/** 让所有（任意筛选组合）资源用量列表缓存刷新，父组件统计卡同步更新 */
async function invalidateUsages() {
  await queryCache.invalidateQueries({
    key: listResourceUsagesQueryKey({
      path: { project_id: currentProjectId.value! },
    }),
  })
}

const saving = ref(false)

/**
 * 导入行立即保存：
 * - 不做重复数据与数量校验，Excel 中的每一行原样提交保存；
 * - 未匹配到已有工序/资源的行由后端按名称自动创建；
 * - 日期优先取行内日期，其次页面筛选日期，最后默认今天。
 */
async function saveImportedRows(rows: ImportedUsageRow[]) {
  const dateOf = (r: ImportedUsageRow) => r.usage_date || usageDate.value || todayIsoLocal()
  const typeOf = (r: ImportedUsageRow) => r.usage_type ?? usageType

  if (rows.length === 0) return

  saving.value = true
  try {
    // 批次名优先取页面筛选日期；未选择页面日期时取首行使用日期
    const batchDate = usageDate.value || dateOf(rows[0]!)
    await createBatch({
      path: { project_id: currentProjectId.value! },
      body: {
        name: `Excel导入 - ${batchDate}`,
        items: rows.map((r) => ({
          task_id: r.task_id || null,
          task_name: r.task_name,
          resource_id: r.resource_id || null,
          resource_name: r.resource_name,
          resource_unit: r.resource_unit,
          resource_unit_price: r.resource_unit_price,
          resource_carbon_factor: r.resource_carbon_factor,
          usage_date: dateOf(r),
          quantity: r.quantity,
          usage_type: typeOf(r),
        })),
      },
    })
    // 自动创建的工序/资源需同步刷新，保证列表立即显示工序编码与资源信息
    await Promise.all([
      invalidateUsages(),
      refreshResources(),
      queryCache.invalidateQueries({
        key: listTasksQueryKey({ path: { project_id: currentProjectId.value! } }),
      }),
    ])
    notifySuccess({
      title: '导入成功',
      description: `已保存 ${rows.length} 条资源用量`,
    })
  } catch (e) {
    await invalidateUsages()
    notifyError({
      title: '保存失败',
      description: e instanceof Error ? e.message : '请检查文件内容',
    })
  } finally {
    saving.value = false
  }
}

// ─── 导入（下拉选：Excel 模板导入 / AI 解析） ─────────────

const router = useRouter()
const importFileInput = ref<HTMLInputElement | null>(null)
const importing = ref(false)
const { mutateAsync: parseDailyReport } = useMutation(parseDailyReportMutation())

const TEMPLATE_URL = `/templates/${encodeURIComponent('碳排放施工监测材料模板.xlsx')}`

// 导入方式下拉（点外部 / Esc 收起）
const importMenuOpen = ref(false)
const importMenuEl = ref<HTMLElement | null>(null)
onClickOutside(importMenuEl, () => (importMenuOpen.value = false))

function onImportMenuKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape') importMenuOpen.value = false
}
watch(importMenuOpen, (isOpen) => {
  if (isOpen) window.addEventListener('keydown', onImportMenuKeydown)
  else window.removeEventListener('keydown', onImportMenuKeydown)
})
onBeforeUnmount(() => window.removeEventListener('keydown', onImportMenuKeydown))

/** 方式一：Excel 模板导入（前端解析模板后立即保存） */
function openImportPicker() {
  importMenuOpen.value = false
  importFileInput.value?.click()
}

/** 方式二：AI 解析（跳转日报 AI 解析向导：上传文件 → AI 生成/选择解析配置 → 解析入库） */
function gotoAiParse() {
  importMenuOpen.value = false
  const id = currentProjectId.value
  if (id == null) return
  router.push(`/project/${id}/daily-report/import`)
}

async function handleImportFileChange(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file || importing.value) return
  // 监测材料模板从 Excel「使用日期」列读取日期（留空则用页面筛选日期或今天），无需先选页面日期
  if (!/\.(xlsx|xls|csv)$/i.test(file.name)) {
    notifyError({ title: '文件格式不支持', description: '请选择 .xlsx / .xls / .csv 文件' })
    return
  }

  importing.value = true
  try {
    const buffer = await file.arrayBuffer()
    // 监测材料模板（分部工程/时间/名称/规格型号/单位/数量[/口径]）→ 前端直接解析
    if (isMonitorMaterialTemplate(buffer)) {
      await importMonitorMaterial(buffer)
      return
    }
    await importDailyReport(file)
  } catch (e) {
    notifyError({
      title: '导入解析失败',
      description: e instanceof Error ? e.message : '请检查文件内容',
    })
  } finally {
    importing.value = false
  }
}

// ─── 监测材料模板导入（前端解析：分部工程 → 工序、名称 → 资源） ──

/** 工序名称 / 编码 → 工序 id（精确名或编码优先，其次互相包含的模糊匹配） */
function matchTaskIdByDivision(division: string): number | null {
  const list = tasks.value
  const key = division.trim()
  const exact =
    list.find((t) => t.name.trim() === key) ??
    list.find((t) => (t.code ?? '').trim().toLowerCase() === key.toLowerCase())
  if (exact) return exact.id
  const fuzzy = list.find(
    (t) => t.name.length >= 2 && (t.name.includes(key) || key.includes(t.name)),
  )
  return fuzzy?.id ?? null
}

async function importMonitorMaterial(buffer: ArrayBuffer) {
  const { rows } = parseMonitorMaterialTemplate(buffer)
  if (rows.length === 0) {
    notifyError({
      title: '未解析到有效数据行',
      description: '请按模板要求填写后再导入',
    })
    return
  }

  // 不做工序/资源匹配、日期缺失或重复数据校验：未匹配的由后端按名称自动创建，每行原样保存
  const imported: ImportedUsageRow[] = rows.map((r) => ({
    task_id: matchTaskIdByDivision(r.division),
    task_name: r.division,
    resource_id: resourceIdByName.value.get(r.name) ?? resourceIdByName.value.get(r.name.trim()) ?? null,
    resource_name: r.name,
    resource_unit: r.unit || undefined,
    resource_unit_price: r.unitPrice ?? undefined,
    resource_carbon_factor: r.carbonFactor ?? undefined,
    quantity: r.quantity,
    usage_date: r.date ?? undefined,
    usage_type: r.usageType ?? undefined,
  }))

  await saveImportedRows(imported)
}

// ─── 施工日报导入（后端解析：默认落到勾选工序，未单选时按文件名自动创建工序） ──

async function importDailyReport(file: File) {
  const reportDate = usageDate.value || todayIsoLocal()
  const targetTaskId = selectedTaskIds.length === 1 ? selectedTaskIds[0] : null
  const fallbackTaskName = file.name.replace(/\.[^.]+$/, '') || '日报导入工序'
  const result = await parseDailyReport({
    path: { project_id: currentProjectId.value! },
    body: { file, usage_date: reportDate, config_id: null },
  })
  // 同名资源数量合并；未匹配资源由后端按名称自动创建
  const rows: ImportedUsageRow[] = result.parsedItems.map((item) => {
    const resourceId = resourceIdByName.value.get(item.resourceName) ?? null
    return {
      task_id: targetTaskId,
      task_name: fallbackTaskName,
      resource_id: resourceId,
      resource_name: item.resourceName,
      resource_unit: item.resourceUnit || undefined,
      quantity: item.quantity,
      usage_date: reportDate,
    }
  })
  await saveImportedRows(rows)
}

// ─── 数据源归一化（摊平为表格行） ────────────────────────────

const tableRows = computed<TableRow[]>(() => {
  const rows: TableRow[] = []
  for (const [taskId, resourceQuantities] of store.allocatedResourceQuantities.entries()) {
    const task = taskMap.value.get(taskId)
    for (const [resourceName, quantity] of Object.entries(resourceQuantities)) {
      if (quantity === 0) continue
      const res = resourceByName.value.get(resourceName)
      rows.push({
        key: `daily-${taskId}-${resourceName}`,
        source: 'daily',
        taskId,
        taskCode: task?.code,
        taskName: task?.name,
        resourceName,
        category: res?.category,
        subCategory: usageSubCategoryOf(
          usageStageOf(resourceName, res?.category),
          resourceName,
          res?.category,
        ),
        stage: usageStageOf(resourceName, res?.category),
        unit: res?.unit,
        quantity,
        usageDate: usageDate.value,
        unitPrice: res?.unitPrice ?? null,
        carbonFactor: res?.carbonFactor ?? null,
      })
    }
  }
  for (const u of records) {
    const res = resourceMap.value.get(u.resourceId)
    const task = taskMap.value.get(u.taskId)
    rows.push({
      key: `usage-${u.id}`,
      source: 'saved',
      id: u.id,
      taskId: u.taskId,
      taskCode: task?.code,
      taskName: task?.name,
      resourceName: res?.name ?? `资源 #${u.resourceId}`,
      category: res?.category,
      subCategory: usageSubCategoryOf(
        usageStageOf(res?.name ?? '', res?.category),
        res?.name ?? '',
        res?.category,
      ),
      stage: usageStageOf(res?.name ?? '', res?.category),
      unit: res?.unit,
      quantity: u.quantity,
      rowKey: `usage-${u.id}`,
      usageDate: (u.usageDate ?? '').slice(0, 10) || usageDate.value,
      unitPrice: res?.unitPrice ?? null,
      carbonFactor: res?.carbonFactor ?? null,
    })
  }
  return rows
})

/** 阶段 tab 切换：全部 / 建材生产 / 建材运输 / 施工建造 / 减碳措施（第一个为「全部」） */
const STAGE_OPTIONS = [
  { value: 'all', label: '全部' },
  { value: 'production', label: '建材生产' },
  { value: 'transport', label: '建材运输' },
  { value: 'construction', label: '施工建造' },
  { value: 'reduction', label: '减碳措施' },
] as const
const stageFilter = ref<(typeof STAGE_OPTIONS)[number]['value']>('all')
/** 工序（左侧侧栏多选）+ 阶段 tab 筛选后的行（类别下拉框的选项来源） */
const stageRows = computed(() => {
  let rows = tableRows.value
  if (selectedTaskIds.length > 0) {
    const idSet = new Set(selectedTaskIds)
    rows = rows.filter((r) => idSet.has(r.taskId))
  }
  if (stageFilter.value !== 'all') rows = rows.filter((r) => r.stage === stageFilter.value)
  return rows
})

/** 行的「类别」显示值：阶段细分（建材 / 用电 / 光伏 等）优先，回退资源类别 */
function categoryLabelOf(row: TableRow): string {
  return row.subCategory ?? (row.category ? categoryConfigMap[row.category].label : '')
}

/** 类别下拉框：仅列出当前 tab 页下实际存在的类别（细分口径） */
const categoryFilter = ref<string>('all')
const categoryOptions = computed<string[]>(() => {
  const set = new Set<string>()
  for (const r of stageRows.value) {
    const label = categoryLabelOf(r)
    if (label) set.add(label)
  }
  return Array.from(set)
})
// 切换 tab / 勾选工序导致类别选项变化时，自动复位为「全部类别」
watch([stageFilter, () => selectedTaskIds.join(',')], () => {
  categoryFilter.value = 'all'
})

/** 资源名称搜索关键字 */
const resourceSearch = ref('')

/** 最终行 = 工序 + 阶段 tab + 类别筛选 + 资源名称搜索 */
const filteredRows = computed(() => {
  const kw = resourceSearch.value.trim().toLowerCase()
  return stageRows.value.filter((r) => {
    if (categoryFilter.value !== 'all' && categoryLabelOf(r) !== categoryFilter.value) {
      return false
    }
    if (kw && !r.resourceName.toLowerCase().includes(kw)) return false
    return true
  })
})

// ─── 列排序：成本 / 碳排放量 / 使用日期（升序 → 降序 → 取消排序） ───
type SummarySortKey = 'cost' | 'emission' | 'date'
const sortKey = ref<SummarySortKey | null>(null)
const sortDir = ref<'asc' | 'desc'>('asc')

function toggleSort(key: SummarySortKey) {
  if (sortKey.value !== key) {
    sortKey.value = key
    sortDir.value = 'asc'
  } else if (sortDir.value === 'asc') {
    sortDir.value = 'desc'
  } else {
    sortKey.value = null
  }
}

const sortedRows = computed(() => {
  const key = sortKey.value
  if (!key) return filteredRows.value
  const dir = sortDir.value === 'asc' ? 1 : -1
  const valueOf = (r: TableRow): number | string => {
    if (key === 'cost') return r.quantity * (r.unitPrice ?? 0)
    if (key === 'emission') return r.quantity * (r.carbonFactor ?? 0)
    return r.usageDate
  }
  return filteredRows.value
    .map((row, idx) => ({ row, idx }))
    .sort((a, b) => {
      const va = valueOf(a.row)
      const vb = valueOf(b.row)
      const cmp =
        typeof va === 'string' && typeof vb === 'string'
          ? va.localeCompare(vb)
          : Number(va) - Number(vb)
      return dir * cmp || a.idx - b.idx
    })
    .map((x) => x.row)
})

// ─── 勾选与批量删除（仅已保存记录可勾选） ──────────────────────

const selectedKeys = ref<Set<string>>(new Set())
const selectableKeys = computed(() =>
  tableRows.value.filter((r) => r.rowKey).map((r) => r.rowKey as string),
)
const allSelected = computed(
  () =>
    selectableKeys.value.length > 0 &&
    selectableKeys.value.every((k) => selectedKeys.value.has(k)),
)
const someSelected = computed(
  () =>
    !allSelected.value &&
    selectableKeys.value.some((k) => selectedKeys.value.has(k)),
)

function toggleRow(key: string) {
  const next = new Set(selectedKeys.value)
  if (next.has(key)) next.delete(key)
  else next.add(key)
  selectedKeys.value = next
}

function toggleAll() {
  selectedKeys.value = allSelected.value
    ? new Set()
    : new Set(selectableKeys.value)
}

async function handleBatchRemove() {
  if (selectedKeys.value.size === 0) {
    notifyError({ title: '请先勾选要删除的数据' })
    return
  }
  const r = await confirmDanger(`确定要删除所选 ${selectedKeys.value.size} 条数据吗？`)
  if (!r.confirmed) return
  const ids = tableRows.value
    .filter((row) => row.rowKey && selectedKeys.value.has(row.rowKey))
    .map((row) => row.id)
    .filter((id): id is number => id != null)
  saving.value = true
  let failed = 0
  try {
    for (const id of ids) {
      try {
        await deleteUsage({ path: { project_id: currentProjectId.value!, id } })
      } catch {
        failed++
      }
    }
    await invalidateUsages()
    notifySuccess({
      title: '删除完成',
      description: `已删除 ${ids.length - failed} 条${failed > 0 ? `，${failed} 条失败` : ''}`,
    })
  } finally {
    saving.value = false
    selectedKeys.value = new Set()
  }
}

// 记录减少时清理已选 key
watch(
  () => tableRows.value.length,
  () => {
    const valid = new Set(selectableKeys.value)
    for (const key of selectedKeys.value) {
      if (!valid.has(key)) selectedKeys.value.delete(key)
    }
  },
)

// ─── 分页（客户端，默认 10 条/页，可切换每页条数） ─────────────

const PAGE_SIZE_OPTIONS = [10, 20, 50, 100] as const
const pageSize = ref<number>(10)
const page = ref(1)
const totalRows = computed(() => filteredRows.value.length)
const pages = computed(() => Math.max(1, Math.ceil(totalRows.value / pageSize.value)))
watch([pages, stageFilter], ([p]) => {
  if (page.value > p) page.value = p
})
watch([resourceSearch, categoryFilter, sortKey, sortDir, pageSize], () => {
  page.value = 1
})
const pagedRows = computed(() => {
  const start = (page.value - 1) * pageSize.value
  return sortedRows.value.slice(start, start + pageSize.value)
})
const pageNumbers = computed(() => {
  const total = pages.value
  const cur = page.value
  const window = 5
  let start = Math.max(1, cur - Math.floor(window / 2))
  const end = Math.min(total, start + window - 1)
  start = Math.max(1, end - window + 1)
  return Array.from({ length: end - start + 1 }, (_, i) => start + i)
})

// ─── 日报批次状态（「移除批次」入口在 card-head） ─────────────

const hasPendingBatch = computed(() => !!store.batchId && store.resourceUsages.length > 0)
const listTitle = computed(() =>
  usageType === 'ACTUAL' ? '实际活动数据列表' : '计划活动数据列表',
)

// ─── 新增 / 编辑（立即保存） ────────────────────────────────

const showEditModal = ref(false)
const editingRecord = ref<ResourceUsageWithTagsResp | null>(null)

function handleAdd() {
  editingRecord.value = null
  showEditModal.value = true
}

function handleEdit(row: TableRow) {
  editingRecord.value = records.find((u) => u.id === row.id) ?? null
  showEditModal.value = true
}

async function handleSubmitEdit(data: {
  // 批量导入契约允许 task_id / resource_id 为空（未匹配工序/资源时按名称自动创建），
  // 编辑弹窗仍要求二者必填，这里按可空声明并在下方校验兜底。
  task_id?: number | null
  resource_id?: number | null
  usage_date?: string
  quantity?: number
}) {
  const taskId = data.task_id ?? editingRecord.value?.taskId
  const resourceId = data.resource_id ?? editingRecord.value?.resourceId
  const quantity = data.quantity ?? editingRecord.value?.quantity
  // 使用日期在弹窗内维护：优先取弹窗填写值，未填则回退页面筛选日期或今天
  const nextUsageDate = data.usage_date || usageDate.value || todayIsoLocal()
  if (!taskId || !resourceId || quantity == null) return

  saving.value = true
  try {
    if (editingRecord.value) {
      await updateUsage({
        path: { project_id: currentProjectId.value!, id: editingRecord.value.id },
        body: { taskId, resourceId, usageDate: nextUsageDate, quantity },
      })
      notifySuccess({ title: '已保存修改' })
    } else {
      await createBatch({
        path: { project_id: currentProjectId.value! },
        body: {
          name: `手动录入 - ${nextUsageDate}`,
          items: [
            {
              task_id: taskId,
              resource_id: resourceId,
              usage_date: nextUsageDate,
              quantity,
              usage_type: usageType,
            },
          ],
        },
      })
      notifySuccess({ title: '新增成功', description: '已保存 1 条资源用量' })
    }
    await invalidateUsages()
    showEditModal.value = false
    editingRecord.value = null
  } catch (e) {
    const err = e as { status?: number }
    await invalidateUsages()
    notifyError({
      title: '保存失败',
      description:
        err?.status === 422
          ? '存在无效的工序或资源引用，请检查后再试'
          : e instanceof Error
            ? e.message
            : '请稍后重试',
    })
  } finally {
    saving.value = false
  }
}

async function handleRemoveRow(row: TableRow) {
  if (row.id == null) return
  const r = await confirmDanger('确定要删除这条资源用量记录吗？')
  if (!r.confirmed) return
  saving.value = true
  try {
    await deleteUsage({ path: { project_id: currentProjectId.value!, id: row.id } })
    await invalidateUsages()
    notifySuccess({ title: '已删除' })
  } catch {
    notifyError({ title: '删除失败', description: '请稍后重试' })
  } finally {
    saving.value = false
  }
}

async function handleRemoveBatch() {
  const r = await confirmDanger(
    '确定要移除这个待提交的日报批次吗？已解析的资源映射与分配数据将一并清除，需重新导入。',
  )
  if (!r.confirmed) return
  // 日报批次未落库，仅清空本地暂存（等价于原「移除批次」）
  store.reset()
}

// ─── 展示辅助 ──────────────────────────────────────────────

/** 金额：千分位 + 两位小数；未知显示 “—” */
function fmtMoney(v: number | null | undefined): string {
  return v == null ? '—' : fmtNumber(v, 2)
}

function rowCost(row: TableRow): string {
  if (row.unitPrice == null) return '—'
  return fmtNumber(row.quantity * row.unitPrice, 2)
}

function fmtFactor(v: number | null | undefined): string {
  return v == null ? '—' : v.toFixed(4)
}

/** 碳排放量（tCO₂）= 用量 × 因子 / 1000 */
function rowEmission(row: TableRow): string {
  if (row.carbonFactor == null) return '—'
  return fmtNumber((row.quantity * row.carbonFactor) / 1000, 2)
}
</script>

<template>
  <div class="panel p-0 flex flex-col">
    <!-- 卡片标题行（底部无横线） -->
    <div class="px-4 pt-3 pb-1 flex items-center justify-between gap-3 flex-wrap">
      <div class="card-title">{{ listTitle }}</div>
      <button
        v-if="hasPendingBatch"
        type="button"
        class="action-text action-delete"
        @click="handleRemoveBatch"
      >
        移除批次
      </button>
    </div>

    <!-- 阶段 tab（全部 / 建材生产 / 建材运输 / 施工建造 / 减碳措施） -->
    <div class="px-4 pt-2">
      <SegmentControl
        v-model="stageFilter"
        :options="[...STAGE_OPTIONS]"
        size="md"
        aria-label="阶段切换"
      />
    </div>

    <!-- 工具行（模板下载/导入/新增/批量删除 居左；资源搜索 + 类别筛选 + 日期筛选 居右） -->
    <div
      class="filter-row flex flex-wrap items-center gap-2 px-4 py-2.5"
    >
      <a
        :href="TEMPLATE_URL"
        download="碳排放施工监测材料模板.xlsx"
        class="btn btn-outline gap-1"
        title="下载碳排放施工监测材料模板（.xlsx）"
      >
        <span class="material-symbols-outlined icon-sm">download</span>
        模板下载
      </a>
      <!-- 导入（下拉选：Excel 模板导入 / AI 解析） -->
      <div ref="importMenuEl" class="relative">
        <button
          type="button"
          class="btn btn-outline gap-1"
          :disabled="importing"
          :aria-expanded="importMenuOpen"
          aria-haspopup="menu"
          title="选择导入方式：Excel 模板导入 / AI 解析"
          @click="importMenuOpen = !importMenuOpen"
        >
          <span v-if="importing" class="loading loading-spinner loading-xs" />
          <span v-else class="material-symbols-outlined icon-sm">upload_file</span>
          {{ importing ? '导入中' : '导入' }}
          <span class="material-symbols-outlined icon-sm">arrow_drop_down</span>
        </button>

        <!-- 弹层（importMenuEl 内 relative 定位；点外部 / Esc 收起） -->
        <div
          v-show="importMenuOpen"
          class="absolute left-0 top-[calc(100%+0.25rem)] z-[60] w-60 rounded-box bg-base-200 border border-base-content/10 shadow-xl overflow-hidden"
          role="menu"
          aria-label="选择导入方式"
        >
          <button
            type="button"
            class="w-full flex items-start gap-2.5 px-3 py-2.5 text-left hover:bg-base-300/50 transition-colors"
            role="menuitem"
            @click="openImportPicker"
          >
            <span class="material-symbols-outlined icon-sm text-primary mt-0.5">table_view</span>
            <span>
              <span class="block text-sm font-medium text-base-content">Excel 模板导入</span>
              <span class="block text-xs text-fg-subtle mt-0.5">
                按活动数据导入模板填写后上传，前端直接解析保存
              </span>
            </span>
          </button>
          <div class="h-px bg-base-content/10" aria-hidden="true" />
          <button
            type="button"
            class="w-full flex items-start gap-2.5 px-3 py-2.5 text-left hover:bg-base-300/50 transition-colors"
            role="menuitem"
            @click="gotoAiParse"
          >
            <span class="material-symbols-outlined icon-sm text-primary mt-0.5">auto_awesome</span>
            <span>
              <span class="block text-sm font-medium text-base-content">AI 解析</span>
              <span class="block text-xs text-fg-subtle mt-0.5">
                上传施工日报，AI 生成解析配置并解析入库（格式不限）
              </span>
            </span>
          </button>
        </div>
      </div>
      <input
        ref="importFileInput"
        type="file"
        accept=".xlsx,.xls,.csv"
        class="hidden"
        aria-label="选择要导入的 Excel 文件"
        @change="handleImportFileChange"
      />
      <button type="button" class="btn btn-primary gap-1" @click="handleAdd">
        <span class="material-symbols-outlined icon-sm">add</span>
        新增
      </button>
      <button
        type="button"
        class="btn btn-outline gap-1 !text-error !border-error/40 hover:!bg-error/10"
        @click="handleBatchRemove"
      >
        <span class="material-symbols-outlined icon-sm">delete</span>
        批量删除
      </button>
      <label class="input ml-auto flex items-center gap-1.5 w-44">
        <span class="material-symbols-outlined icon-xs opacity-50" aria-hidden="true">search</span>
        <input
          v-model="resourceSearch"
          type="text"
          class="grow min-w-0"
          placeholder="搜索资源名称"
          aria-label="搜索资源名称"
        />
        <button
          v-if="resourceSearch"
          type="button"
          class="material-symbols-outlined icon-xs cursor-pointer hover:text-error shrink-0"
          aria-label="清除资源搜索"
          @click="resourceSearch = ''"
        >
          close
        </button>
      </label>
      <label class="flex items-center gap-2">
        <span class="text-xs text-fg-muted shrink-0">类别</span>
        <select v-model="categoryFilter" class="select w-32" aria-label="类别筛选">
          <option value="all">全部类别</option>
          <option v-for="c in categoryOptions" :key="c" :value="c">{{ c }}</option>
        </select>
      </label>
      <DatePicker v-model="usageDate" class="w-44 shrink-0" aria-label="按使用日期筛选" />
    </div>

    <!-- 数据表格（左右留 16px 间距，与工具行按钮/日期筛选对齐；区域随卡片伸缩） -->
    <div class="overflow-auto flex-1 min-h-0 px-4">
      <table class="table summary-table">
        <thead>
          <tr>
            <th class="w-9 text-center">
              <input
                type="checkbox"
                class="checkbox checkbox-sm"
                :checked="allSelected"
                :indeterminate="someSelected"
                aria-label="全选"
                @change="toggleAll"
              />
            </th>
            <th class="w-[68px] text-center">阶段</th>
            <th class="text-center">类别</th>
            <th class="w-[110px] text-center">工序编码</th>
            <th class="w-[160px] text-left">资源名称</th>
            <th class="text-center">用量</th>
            <th class="text-center">单位</th>
            <th class="text-center">单价（元）</th>
            <th class="text-center">碳排放因子</th>
            <th class="text-center">
              <button
                type="button"
                class="sort-th"
                :class="{ active: sortKey === 'cost' }"
                :title="sortKey === 'cost' ? (sortDir === 'asc' ? '当前成本升序，点击切换为降序' : '当前成本降序，点击取消排序') : '按成本升序排序'"
                @click="toggleSort('cost')"
              >
                成本（元）
                <span v-if="sortKey === 'cost'" class="sort-tag">{{ sortDir === 'asc' ? '升序' : '降序' }}</span>
                <span v-else class="material-symbols-outlined icon-xs opacity-40">swap_vert</span>
              </button>
            </th>
            <th class="text-center">
              <button
                type="button"
                class="sort-th"
                :class="{ active: sortKey === 'emission' }"
                :title="sortKey === 'emission' ? (sortDir === 'asc' ? '当前碳排放升序，点击切换为降序' : '当前碳排放降序，点击取消排序') : '按碳排放量升序排序'"
                @click="toggleSort('emission')"
              >
                碳排放量(tCO₂)
                <span v-if="sortKey === 'emission'" class="sort-tag">{{ sortDir === 'asc' ? '升序' : '降序' }}</span>
                <span v-else class="material-symbols-outlined icon-xs opacity-40">swap_vert</span>
              </button>
            </th>
            <th class="text-center">
              <button
                type="button"
                class="sort-th"
                :class="{ active: sortKey === 'date' }"
                :title="sortKey === 'date' ? (sortDir === 'asc' ? '当前日期升序，点击切换为降序' : '当前日期降序，点击取消排序') : '按使用日期升序排序'"
                @click="toggleSort('date')"
              >
                使用日期
                <span v-if="sortKey === 'date'" class="sort-tag">{{ sortDir === 'asc' ? '升序' : '降序' }}</span>
                <span v-else class="material-symbols-outlined icon-xs opacity-40">swap_vert</span>
              </button>
            </th>
            <th class="w-[100px] text-center">操作</th>
          </tr>
        </thead>
        <tbody v-if="pagedRows.length > 0">
          <tr v-for="row in pagedRows" :key="row.key">
            <td class="text-center">
              <input
                v-if="row.rowKey"
                type="checkbox"
                class="checkbox checkbox-sm"
                :checked="selectedKeys.has(row.rowKey)"
                :aria-label="`选择 ${row.resourceName}`"
                @change="toggleRow(row.rowKey!)"
              />
            </td>
            <td class="text-center">
              <span
                class="text-[11px] font-medium px-1.5 py-0.5 rounded-full whitespace-nowrap"
                :class="USAGE_STAGE_BADGE_CLS[row.stage]"
              >
                {{ USAGE_STAGE_LABEL[row.stage] }}
              </span>
            </td>
            <td class="text-center text-fg-muted whitespace-nowrap">{{ categoryLabelOf(row) }}</td>
            <td
              class="text-center font-num whitespace-nowrap max-w-[110px]"
              :title="row.taskName ? `${row.taskCode ?? ''} ${row.taskName}`.trim() : row.taskCode"
            >
              <div class="truncate">{{ row.taskCode || '—' }}</div>
            </td>
            <td class="text-left font-medium max-w-[160px]">
              <div class="truncate" :title="row.resourceName">{{ row.resourceName }}</div>
            </td>
            <td class="text-center font-num">{{ fmtNumber(row.quantity, 2) }}</td>
            <td class="text-center">{{ row.unit ?? '—' }}</td>
            <td class="text-center font-num">{{ fmtMoney(row.unitPrice) }}</td>
            <td class="text-center font-num">{{ fmtFactor(row.carbonFactor) }}</td>
            <td class="text-center font-num">{{ rowCost(row) }}</td>
            <td class="text-center font-num">{{ rowEmission(row) }}</td>
            <td class="text-center text-fg-muted whitespace-nowrap">{{ row.usageDate || '—' }}</td>
            <td class="text-center whitespace-nowrap">
              <template v-if="row.source === 'saved'">
                <button type="button" class="action-text" @click="handleEdit(row)">编辑</button>
                <button type="button" class="action-text action-delete" @click="handleRemoveRow(row)">
                  删除
                </button>
              </template>
              <span v-else class="badge badge-sm badge-neutral">日报</span>
            </td>
          </tr>
        </tbody>
      </table>
      <div v-if="pagedRows.length === 0" class="py-10 text-center text-sm text-fg-subtle">
        {{
          stageFilter === 'all' && selectedTaskIds.length === 0
            ? '暂无数据，点击新增或导入进行数据补充'
            : '暂无匹配数据'
        }}
      </div>
    </div>

    <!-- 分页（每页条数可选；底部无横线，计数文字不换行） -->
    <div
      v-if="totalRows > 0"
      class="flex flex-wrap items-center justify-between gap-2 px-4 py-2 text-[13px] text-fg-muted shrink-0"
    >
      <div class="flex items-center gap-3">
        <span class="whitespace-nowrap">共 {{ totalRows }} 条<span v-if="pages > 1"> · 第 {{ page }}/{{ pages }} 页</span></span>
        <label class="flex items-center gap-1.5">
          <span class="whitespace-nowrap">每页</span>
          <select
            v-model.number="pageSize"
            class="select select-sm w-18"
            aria-label="每页条数"
          >
            <option v-for="opt in PAGE_SIZE_OPTIONS" :key="opt" :value="opt">{{ opt }}</option>
          </select>
          <span>条</span>
        </label>
      </div>
      <div v-if="pages > 1" class="flex items-center gap-1">
        <button
          type="button"
          class="btn btn-sm min-w-7"
          :disabled="page <= 1"
          aria-label="上一页"
          @click="page--"
        >
          ‹
        </button>
        <button
          v-for="p in pageNumbers"
          :key="p"
          type="button"
          class="btn btn-sm min-w-7"
          :class="{ 'btn-primary': p === page }"
          @click="page = p"
        >
          {{ p }}
        </button>
        <button
          type="button"
          class="btn btn-sm min-w-7"
          :disabled="page >= pages"
          aria-label="下一页"
          @click="page++"
        >
          ›
        </button>
      </div>
    </div>

    <!-- 新增/编辑弹窗 -->
    <ResourceUsageEntryForm
      v-model:show="showEditModal"
      :mode="editingRecord ? 'update' : 'create'"
      :usage-date="usageDate"
      :usage-type="usageType"
      :is-submitting="saving"
      :initial-value="
        editingRecord
          ? {
              task_id: editingRecord.taskId,
              resource_id: editingRecord.resourceId,
              usage_date: editingRecord.usageDate?.slice(0, 10),
              quantity: editingRecord.quantity,
            }
          : null
      "
      :title="editingRecord ? '编辑活动数据' : '新增活动数据'"
      @submit="handleSubmitEdit"
      @cancel="(editingRecord = null)"
    />
  </div>
</template>

<style scoped>
/* 工具行等高：资源搜索 / 类别 / 日期输入与按钮同高（36px） */
.filter-row .input,
.filter-row .select {
  height: 2.25rem;
}

/* 紧凑表格：收窄单元格内边距与字号，默认比例下 13 列完整展示而不出现横向滚动条 */
.summary-table {
  font-size: 0.75rem;
}
.summary-table :deep(th),
.summary-table :deep(td) {
  padding: 0.25rem 0.375rem;
}
.summary-table :deep(th) {
  white-space: nowrap;
}
.summary-table :deep(thead th) {
  position: sticky;
  top: 0;
  z-index: 1;
  background: var(--color-primary);
}

/* 可排序表头（文字升降序标识，不使用上下箭头） */
.sort-th {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 2px;
  font-weight: 600;
  cursor: pointer;
  color: inherit;
  transition: color 0.15s;
}
.sort-th:hover,
.sort-th.active {
  color: var(--color-primary);
}
.sort-tag {
  font-size: 10px;
  font-weight: 500;
  line-height: 1.2;
  padding: 0 3px;
  border-radius: 3px;
  background: color-mix(in oklch, var(--color-primary) 12%, transparent);
}
</style>
