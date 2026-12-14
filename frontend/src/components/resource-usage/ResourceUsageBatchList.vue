<script setup lang="ts">
/**
 * ResourceUsageBatchList - 历史 tab 的批次分块列表
 *
 * 按 (usage-date, batch-id) 复合分块，每行展示一个分块：
 * - 日期（usageDate）
 * - 记录数
 * - 来源（手动 / 日报）
 * - 备注（手动批次取 manualBatch.name；日报导入为空）
 * - 操作：查看详情、删除分块记录
 *
 * 分块键：手动 batch 用 manualBatchId (number)，日报 batch 用 batchId (string)，
 * 与 usageDate 拼接成复合 chunkKey；同一批次含多天记录时会显示为多行。
 */
import { computed, ref, watch } from 'vue'
import type { ResourceUsageWithTagsResp, TagResp } from '@/client/types.gen'
import { getUsageBatchId, getUsageChunkKey } from '@/composables/useResourceUsageApi'
import { useConfirm } from '@/composables/useConfirm'
import { getSliceColor } from '@/utils/themeColors'
import TableEmptyState from '@/components/common/TableEmptyState.vue'
import PaginationBar from '@/components/common/PaginationBar.vue'

const { usages, loading = false } = defineProps<{
  usages: ResourceUsageWithTagsResp[]
  loading?: boolean
}>()

const emit = defineEmits<{
  /** 点击「查看详情」 */
  'view-detail': [chunkKey: string]
  /** 删除该分块（同一 batch 的其它日期分块不受影响） */
  'delete-batch': [chunkKey: string, records: ResourceUsageWithTagsResp[]]
  /** 为整个 batch 打标 */
  'tags-batch': [records: ResourceUsageWithTagsResp[]]
}>()

const { confirmDanger } = useConfirm()

interface BatchGroup {
  /** 复合键：`${usageDate}|${batchId}`（manualBatchId 或 batchId） */
  chunkKey: string
  /** 原始 id（number for manual, string for daily-report） */
  rawId: string | number
  usageDate: string
  count: number
  latestCreatedAt: string
  /** 备注（手动批次取 manualBatch.name；日报导入为空） */
  remark: string
  records: ResourceUsageWithTagsResp[]
  source: 'manual' | 'daily-report' | 'unknown'
  /** 组内记录的类型口径（同一批次通常统一；取首条） */
  usageType: 'ACTUAL' | 'PLANNED' | null
  /** 组内所有记录的标签并集（按 tag.id 去重） */
  tags: TagResp[]
}

/** 聚合 batch 内所有记录的标签，按 id 去重 */
function groupTags(records: ResourceUsageWithTagsResp[]): TagResp[] {
  const map = new Map<number, TagResp>()
  for (const r of records) {
    for (const t of r.tags ?? []) {
      if (!map.has(t.id)) map.set(t.id, t)
    }
  }
  return Array.from(map.values())
}

const MAX_TAGS_VISIBLE = 2

function visibleTags(group: BatchGroup) {
  return group.tags.slice(0, MAX_TAGS_VISIBLE)
}

function hiddenTagCount(group: BatchGroup): number {
  return Math.max(0, group.tags.length - MAX_TAGS_VISIBLE)
}

function tagListText(group: BatchGroup): string {
  return group.tags.map((t) => t.name).join('、')
}

const groups = computed<BatchGroup[]>(() => {
  const map = new Map<string, BatchGroup>()
  for (const u of usages) {
    const chunkKey = getUsageChunkKey(u)
    if (chunkKey === null) continue
    const rawId = getUsageBatchId(u)
    if (rawId === null) continue
    if (!map.has(chunkKey)) {
      map.set(chunkKey, {
        chunkKey,
        rawId,
        usageDate: (u.usageDate ?? '').slice(0, 10),
        count: 0,
        latestCreatedAt: u.createdAt,
        remark: u.manualBatch?.name ?? '',
        records: [],
        source:
          u.manualBatchId !== null && u.manualBatchId !== undefined ? 'manual' : 'daily-report',
        usageType: u.usageType ?? null,
        tags: [],
      })
    }
    const g = map.get(chunkKey)!
    g.count += 1
    g.records.push(u)
    if (u.createdAt > g.latestCreatedAt) g.latestCreatedAt = u.createdAt
  }
  const result = Array.from(map.values()).sort((a, b) => {
    if (a.usageDate !== b.usageDate) return a.usageDate < b.usageDate ? 1 : -1
    return a.latestCreatedAt < b.latestCreatedAt ? 1 : -1
  })
  for (const g of result) g.tags = groupTags(g.records)
  return result
})

// ─── 分页（客户端） ───────────────────────────────────────
const currentPage = ref(1)
const pageSize = ref(10)
const pagedGroups = computed<BatchGroup[]>(() => {
  const start = (currentPage.value - 1) * pageSize.value
  return groups.value.slice(start, start + pageSize.value)
})
watch([() => groups.value.length, pageSize], () => {
  const pages = Math.max(1, Math.ceil(groups.value.length / pageSize.value))
  if (currentPage.value > pages) currentPage.value = pages
})

function formatDate(iso: string) {
  return iso.slice(0, 10)
}
function sourceLabel(s: BatchGroup['source']) {
  if (s === 'manual') return '手动录入'
  if (s === 'daily-report') return '日报导入'
  return '未知来源'
}
function sourceBadgeClass(s: BatchGroup['source']) {
  if (s === 'manual') return 'badge-info'
  if (s === 'daily-report') return 'badge-neutral'
  return 'badge-ghost'
}
function usageTypeLabel(t: BatchGroup['usageType']) {
  if (t === 'ACTUAL') return '实际'
  if (t === 'PLANNED') return '计划'
  return ''
}
function usageTypeBadgeClass(t: BatchGroup['usageType']) {
  if (t === 'ACTUAL') return 'badge-success'
  if (t === 'PLANNED') return 'badge-warning'
  return 'badge-ghost'
}
function batchLabel(g: BatchGroup) {
  // 缩短手动批次 ID 显示，避免大整数影响阅读；title 属性保留完整 ID 便于悬停查看
  if (g.source === 'manual') return `#${String(g.rawId).slice(-6)}`
  return String(g.rawId).slice(0, 8) + '...'
}

async function handleDelete(group: BatchGroup) {
  const r = await confirmDanger(`确定要删除该分块（${group.count} 条记录）吗？此操作不可恢复。`)
  if (r.confirmed) emit('delete-batch', group.chunkKey, group.records)
}

const tableHeaders = [
  { key: 'date', label: '使用日期', width: 'w-32' },
  { key: 'count', label: '记录数', width: 'w-24' },
  { key: 'source', label: '来源', width: 'w-32' },
  { key: 'remark', label: '备注', width: 'flex-1' },
  { key: 'tags', label: '标签', width: 'w-52' },
  { key: 'batch', label: '批次', width: 'w-32' },
  { key: 'actions', label: '操作', width: 'w-56' },
]
</script>

<template>
  <div class="">
    <div class="overflow-x-auto px-4">
      <table class="table">
        <thead>
          <tr>
            <th v-for="h in tableHeaders" :key="h.key" :class="[h.width]">
              {{ h.label }}
            </th>
          </tr>
        </thead>
        <tbody>
          <template v-if="groups.length > 0">
            <tr
              v-for="g in pagedGroups"
              :key="g.chunkKey"
              class="hover:bg-base-content/5 transition-colors"
            >
              <td>{{ formatDate(g.usageDate) }}</td>
              <td>
                <span class="badge badge-sm badge-primary">{{ g.count }} 条</span>
              </td>
              <td>
                <span class="flex items-center gap-1">
                  <span class="badge badge-sm" :class="sourceBadgeClass(g.source)">
                    {{ sourceLabel(g.source) }}
                  </span>
                  <span
                    v-if="g.usageType"
                    class="badge badge-sm"
                    :class="usageTypeBadgeClass(g.usageType)"
                  >
                    {{ usageTypeLabel(g.usageType) }}
                  </span>
                </span>
              </td>
              <td>
                <span v-if="g.remark" class="text-sm text-base-content/80">{{ g.remark }}</span>
                <span v-else class="text-sm text-fg-muted">—</span>
              </td>
              <td>
                <!-- 标签列：组内记录标签并集，超限折叠为 +N，悬浮查看全量 -->
                <div
                  v-if="g.tags.length > 0"
                  class="flex items-center gap-1 overflow-hidden"
                  :title="tagListText(g)"
                >
                  <span
                    v-for="(tag, index) in visibleTags(g)"
                    :key="tag.id"
                    class="inline-flex items-center gap-1 h-5 px-1.5 rounded-full border text-[10px] whitespace-nowrap shrink-0"
                    :style="{
                      backgroundColor: `${getSliceColor(index)}14`,
                      borderColor: `${getSliceColor(index)}3d`,
                    }"
                  >
                    <span
                      class="w-1.5 h-1.5 rounded-full shrink-0"
                      :style="{ backgroundColor: getSliceColor(index) }"
                    ></span>
                    <span class="text-fg-muted">{{ tag.name }}</span>
                  </span>
                  <span
                    v-if="hiddenTagCount(g) > 0"
                    class="inline-flex items-center h-5 px-1.5 rounded-full border border-base-content/20 bg-base-200/60 text-[10px] font-mono text-fg-subtle whitespace-nowrap shrink-0"
                  >
                    +{{ hiddenTagCount(g) }}
                  </span>
                </div>
                <span v-else class="text-xs text-fg-subtle">未打标</span>
              </td>
              <td>
                <span class="font-mono text-xs text-base-content/70" :title="String(g.rawId)">
                  {{ batchLabel(g) }}
                </span>
              </td>
              <td>
                <div class="flex items-center gap-1">
                  <button
                    type="button"
                    class="action-text"
                    title="为整批打标"
                    @click="emit('tags-batch', g.records)"
                  >
                    打标
                  </button>
                  <button
                    type="button"
                    class="action-text"
                    title="查看详情"
                    @click="emit('view-detail', g.chunkKey)"
                  >
                    查看
                  </button>
                  <button
                    type="button"
                    class="action-text action-delete"
                    title="删除该分块记录"
                    @click="handleDelete(g)"
                  >
                    删除
                  </button>
                </div>
              </td>
            </tr>
          </template>
          <TableEmptyState
            v-else
            :colspan="tableHeaders.length"
            title="暂无录入批次"
            description="切换到「录入」标签添加第一条记录"
            icon="inventory_2"
          />
        </tbody>
      </table>
    </div>
    <div v-if="groups.length > 0" class="border-t border-base-content/5">
      <PaginationBar v-model:current="currentPage" v-model:page-size="pageSize" :total="groups.length" />
    </div>
  </div>
</template>
