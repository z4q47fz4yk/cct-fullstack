<script setup lang="ts">
import { computed } from 'vue'
import type { TaskWithTagsResp, BlockResp, BuildingResp } from '@/client/types.gen'
import { getSliceColor } from '@/utils/themeColors'
import TableEmptyState from '@/components/common/TableEmptyState.vue'

const {
  tasks,
  deletingId,
  blocks = [],
  buildings = [],
  startIndex = 0,
} = defineProps<{
  tasks: TaskWithTagsResp[]
  deletingId?: number | null
  blocks?: BlockResp[]
  buildings?: BuildingResp[]
  /** 当前页起始序号偏移（用于跨页连续编号） */
  startIndex?: number
}>()

const emit = defineEmits<{
  (e: 'edit', task: TaskWithTagsResp): void
  (e: 'delete', task: TaskWithTagsResp): void
  (e: 'addPredecessor', task: TaskWithTagsResp): void
  (e: 'managePredecessors', task: TaskWithTagsResp): void
}>()

const tableHeaders = [
  { key: 'index', label: '序号', width: 'w-14', center: true },
  { key: 'code', label: '任务编码', width: 'w-32', center: true },
  { key: 'name', label: '任务名称', width: 'w-44', center: false },
  { key: 'scope', label: '关联区块', width: 'w-32', center: true },
  { key: 'building', label: '关联楼栋', width: 'w-32', center: true },
  { key: 'quantity', label: '工程量', width: 'w-28', center: true },
  { key: 'category', label: '类别', width: 'w-24', center: true },
  { key: 'completed', label: '完成度', width: 'w-24', center: true },
  { key: 'duration', label: '工期(天)', width: 'w-20', center: true },
  { key: 'depType', label: '依赖类型', width: 'w-24', center: true },
  { key: 'lag', label: '滞后天数（d）', width: 'w-28', center: true },
  { key: 'predecessors', label: '前置任务', width: 'w-44', center: false },
  { key: 'description', label: '任务说明', width: 'w-40', center: false },
  { key: 'actions', label: '操作', width: 'w-[132px]', center: true },
]

const blockNameById = computed(() => new Map(blocks.map((b) => [b.id, b.name])))
const buildingById = computed(() => new Map(buildings.map((b) => [b.id, b])))

/** 关联列文案列表：全部关联区块（去重）；仅有楼栋关联的历史工序回退展示其所属区块 */
function scopeLabels(task: TaskWithTagsResp): string[] {
  const labels: string[] = []
  const blockIds = new Set<number>(task.blockIds ?? [])
  if (blockIds.size === 0 && task.buildingId != null) {
    const bld = buildingById.value.get(task.buildingId)
    if (bld?.blockId != null) blockIds.add(bld.blockId)
  }
  for (const bid of blockIds) {
    const name = blockNameById.value.get(bid)
    if (name) labels.push(name)
  }
  return labels
}

/** 关联楼栋名称 */
function buildingName(task: TaskWithTagsResp): string {
  if (task.buildingId == null) return ''
  return buildingById.value.get(task.buildingId)?.name ?? ''
}

/** 前置任务列：每行最多展示的编码 chip 数 */
const MAX_PREDECESSORS_VISIBLE = 2

function visiblePredecessors(task: TaskWithTagsResp) {
  return (task.predecessors ?? []).slice(0, MAX_PREDECESSORS_VISIBLE)
}

function hiddenPredecessorCount(task: TaskWithTagsResp): number {
  return Math.max(0, (task.predecessors?.length ?? 0) - MAX_PREDECESSORS_VISIBLE)
}

function predecessorListText(task: TaskWithTagsResp): string {
  return (task.predecessors ?? [])
    .map((p) => `${p.code} ${p.name}（${p.type} ${formatLag(p.lag)}）`)
    .join('、')
}

/** 滞后天数格式化：正数显示 +7，负数显示 -7，0 显示 0 */
function formatLag(lag: number): string {
  if (lag > 0) return `+${lag}`
  return `${lag}`
}

function truncateDescription(desc: string, maxLength: number = 50): string {
  if (!desc) return ''
  return desc.length > maxLength ? desc.slice(0, maxLength) + '...' : desc
}
</script>

<template>
  <div class="overflow-x-auto px-4">
    <table class="table task-table">
      <thead>
        <tr class="">
          <th
            v-for="header in tableHeaders"
            :key="header.key"
            :class="[
              header.width,
              'whitespace-nowrap',
              header.center ? 'text-center' : 'text-left',
            ]"
          >
            {{ header.label }}
          </th>
        </tr>
      </thead>
      <tbody>
        <template v-if="tasks.length > 0">
          <tr
            v-for="(task, index) in tasks"
            :key="task.id"
            class="hover:bg-base-300/30 transition-colors"
          >
            <!-- 序号（跨页连续编号） -->
            <td class="text-center">
              <span class="font-num text-fg-muted">{{ startIndex + index + 1 }}</span>
            </td>
            <!-- 任务编码（与其他列一致的普通文本，关键路径以红色文字标识） -->
            <td class="text-center">
              <span
                class="font-num text-nowrap"
                :class="task.isCritical ? 'text-error font-medium' : 'text-base-content'"
              >
                {{ task.code }}
              </span>
            </td>

            <!-- 任务名称（左对齐） -->
            <td class="text-left">
              <div
                class="font-medium text-base-content truncate max-w-45"
                :class="{ 'text-error': task.isCritical }"
                :title="task.name"
              >
                {{ task.name }}
              </div>
            </td>

            <!-- 关联区块 -->
            <td class="text-center">
              <div
                v-if="scopeLabels(task).length > 0"
                class="flex flex-wrap justify-center gap-1 max-w-44 mx-auto"
              >
                <span
                  v-for="label in scopeLabels(task)"
                  :key="label"
                  class="badge badge-sm badge-outline text-nowrap"
                >
                  {{ label }}
                </span>
              </div>
              <span v-else class="text-sm text-neutral-content italic">项目级</span>
            </td>

            <!-- 关联楼栋 -->
            <td class="text-center">
              <span
                v-if="buildingName(task)"
                class="badge badge-sm badge-outline text-nowrap"
                :title="buildingName(task)"
              >
                {{ buildingName(task) }}
              </span>
              <span v-else class="text-sm text-neutral-content italic">未关联</span>
            </td>

            <!-- 工程量 -->
            <td class="text-center">
              <span
                v-if="task.quantity != null"
                class="font-num text-sm text-nowrap"
                :title="`工程量 ${task.quantity} ${task.quantityUnit || ''}`"
              >
                {{ task.quantity }} {{ task.quantityUnit }}
              </span>
              <span v-else class="text-sm text-neutral-content italic">—</span>
            </td>

            <!-- 类别 -->
            <td class="text-center">
              <span v-if="task.category" class="text-sm text-nowrap" :title="task.category">
                {{ task.category }}
              </span>
              <span v-else class="text-sm text-neutral-content italic">—</span>
            </td>

            <!-- 完成度 -->
            <td class="text-center">
              <div class="flex items-center justify-center gap-1.5">
                <span class="font-num text-fg-muted">
                  {{ Math.round((task.completed ?? 0) * 100) }}%
                </span>
                <span class="w-10 h-1.5 rounded-full bg-base-content/10 overflow-hidden shrink-0">
                  <i
                    class="block h-full bg-primary"
                    :style="{ width: `${Math.round((task.completed ?? 0) * 100)}%` }"
                  />
                </span>
              </div>
            </td>

            <!-- 工期 -->
            <td class="text-center">
              <span class="font-num font-medium">{{ task.duration }}</span>
            </td>

            <!-- 依赖类型（与前置任务一一对应，展示 FF / SS / FS） -->
            <td class="text-center">
              <div v-if="task.predecessors?.length" class="flex items-center justify-center gap-1">
                <span
                  v-for="p in visiblePredecessors(task)"
                  :key="p.id"
                  class="badge badge-sm badge-neutral font-num"
                  :title="`${p.code} ${p.name}：${p.type}`"
                >
                  {{ p.type }}
                </span>
                <span
                  v-if="hiddenPredecessorCount(task) > 0"
                  class="text-[10px] text-fg-subtle"
                  :title="predecessorListText(task)"
                >
                  +{{ hiddenPredecessorCount(task) }}
                </span>
              </div>
              <span v-else class="text-fg-subtle">—</span>
            </td>

            <!-- 滞后天数（d）（与前置任务一一对应，显示 +7 / -7 / 0） -->
            <td class="text-center">
              <div
                v-if="task.predecessors?.length"
                class="flex items-center justify-center gap-1.5"
              >
                <span
                  v-for="p in visiblePredecessors(task)"
                  :key="p.id"
                  class="font-num text-xs"
                  :class="p.lag > 0 ? 'text-warning' : p.lag < 0 ? 'text-success' : 'text-fg-muted'"
                  :title="`${p.code} 滞后天数：${formatLag(p.lag)} 天`"
                >
                  {{ formatLag(p.lag) }}
                </span>
              </div>
              <span v-else class="text-fg-subtle">—</span>
            </td>

            <!-- 前置任务（左对齐） -->
            <td class="text-left">
              <div
                v-if="task.predecessors && task.predecessors.length > 0"
                class="flex items-center justify-start gap-1 overflow-hidden"
                :title="predecessorListText(task)"
              >
                <span
                  v-for="(p, index) in visiblePredecessors(task)"
                  :key="p.id"
                  class="inline-flex items-center h-5 px-1.5 rounded-md border text-[10px] font-num whitespace-nowrap shrink-0"
                  :style="{
                    backgroundColor: `${getSliceColor(index)}14`,
                    borderColor: `${getSliceColor(index)}3d`,
                    color: getSliceColor(index),
                  }"
                >
                  {{ p.code }}
                </span>
                <span
                  v-if="hiddenPredecessorCount(task) > 0"
                  class="inline-flex items-center h-5 px-1.5 rounded-md border border-base-content/20 bg-base-200/60 text-[10px] font-num text-fg-subtle whitespace-nowrap shrink-0"
                >
                  +{{ hiddenPredecessorCount(task) }}
                </span>
                <button
                  type="button"
                  class="btn btn-ghost btn-xs btn-square shrink-0 ml-0.5"
                  :title="`管理前置任务 (${task.predecessors.length})`"
                  :aria-label="`管理前置任务，共 ${task.predecessors.length} 个`"
                  @click="emit('managePredecessors', task)"
                >
                  <span class="material-symbols-outlined icon-sm">tune</span>
                </button>
              </div>
              <button
                v-else
                type="button"
                class="btn btn-ghost btn-xs gap-1 text-fg-subtle"
                title="添加前置任务"
                @click="emit('addPredecessor', task)"
              >
                <span class="material-symbols-outlined icon-sm">add_link</span>
                <span>添加</span>
              </button>
            </td>

            <!-- 任务说明（左对齐） -->
            <td class="text-left max-w-40">
              <div
                v-if="task.description"
                class="text-sm text-base-content/70 truncate max-w-75"
                :title="task.description"
              >
                {{ truncateDescription(task.description, 60) }}
              </div>
              <span v-else class="text-sm text-neutral-content italic">-</span>
            </td>

            <!-- 操作 -->
            <td class="text-center">
              <div class="flex items-center justify-center gap-1">
                <button type="button" class="action-text" title="编辑" @click="emit('edit', task)">
                  编辑
                </button>
                <button
                  type="button"
                  class="action-text action-delete"
                  :disabled="deletingId === task.id"
                  :aria-label="deletingId === task.id ? '正在删除...' : `删除任务 ${task.name}`"
                  title="删除"
                  @click="emit('delete', task)"
                >
                  <span
                    v-if="deletingId === task.id"
                    class="loading loading-spinner loading-xs"
                    aria-hidden="true"
                  />
                  删除
                </button>
              </div>
            </td>
          </tr>
        </template>

        <!-- 空状态 -->
        <TableEmptyState
          v-else
          :colspan="tableHeaders.length"
          title="暂无任务"
          description="点击添加按钮创建第一个任务"
          icon="task_alt"
        />
      </tbody>
    </table>
  </div>
</template>
