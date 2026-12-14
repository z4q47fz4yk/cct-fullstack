<script setup lang="ts">
import type { Resource, ResourceCategory } from '@/types/resource'
import { categoryConfigMap } from '@/types/resource'
import type { ResourceWithConfigResp } from '@/client/types.gen'
import { fmtNumber } from '@/utils/format'
import TableEmptyState from '@/components/common/TableEmptyState.vue'

const { resources } = defineProps<{
  /**
   * 当前页资源；每条已通过 listResources 的 include_* 选项附带
   * `tags` / `constraint` / `reuse_config` 字段，无需调用方额外注入 Map。
   */
  resources: ResourceWithConfigResp[]
  /** 兼容保留：当前筛选分类（行内类别优先取 resource.category） */
  category?: ResourceCategory
}>()

const emit = defineEmits<{
  (e: 'edit', resource: Resource): void
  (e: 'delete', resource: Resource): void
}>()

/** 列顺序与编辑弹窗字段一致；除资源名称左对齐外其余均居中 */
const tableHeaders = [
  { key: 'category', label: '资源类别', width: 'w-20' },
  { key: 'name', label: '资源名称', width: 'w-28' },
  { key: 'unitPrice', label: '单价', width: 'w-24' },
  { key: 'unit', label: '计量单位', width: 'w-20' },
  { key: 'carbonFactor', label: '因子系数', width: 'w-24' },
  { key: 'factorUnit', label: '因子单位', width: 'w-24' },
  { key: 'description', label: '描述', width: 'w-44' },
  { key: 'maxUsage', label: '日用量上限', width: 'w-28' },
  { key: 'actions', label: '操作', width: 'w-[120px]' },
] as const
</script>

<template>
  <div class="overflow-x-auto px-4">
    <table class="table">
      <thead>
        <tr>
          <th
            v-for="header in tableHeaders"
            :key="header.key"
            :class="[header.width, header.key === 'name' ? 'text-left' : 'text-center']"
          >
            {{ header.label }}
          </th>
        </tr>
      </thead>
      <tbody>
        <template v-if="resources.length > 0">
          <tr
            v-for="resource in resources"
            :key="resource.id"
            class="hover:bg-base-300/30 transition-colors"
          >
            <!-- 资源类别 -->
            <td class="text-center whitespace-nowrap">
              <span class="badge badge-sm badge-outline">
                {{ categoryConfigMap[resource.category]?.label ?? resource.category }}
              </span>
            </td>

            <!-- 资源名称（左对齐） -->
            <td class="text-left font-medium text-base-content">
              <div class="truncate" :title="resource.name">{{ resource.name }}</div>
            </td>

            <!-- 单价 -->
            <td class="text-center font-num font-medium whitespace-nowrap">
              {{ fmtNumber(resource.unitPrice, 2) }}
            </td>

            <!-- 计量单位 -->
            <td class="text-center text-fg-muted whitespace-nowrap">{{ resource.unit || '—' }}</td>

            <!-- 因子系数 -->
            <td class="text-center font-num whitespace-nowrap">
              {{ fmtNumber(resource.carbonFactor, 4) }}
            </td>

            <!-- 因子单位 -->
            <td class="text-center text-fg-muted text-nowrap">
              {{ resource.unit ? `kg/${resource.unit}` : '—' }}
            </td>

            <!-- 描述 -->
            <td class="text-center">
              <div
                v-if="(resource.description ?? '').trim()"
                class="truncate max-w-44 text-fg-muted"
                :title="resource.description"
              >
                {{ resource.description }}
              </div>
              <span v-else class="text-fg-subtle">—</span>
            </td>

            <!-- 日用量上限 -->
            <td class="text-center whitespace-nowrap">
              <span
                v-if="resource.constraint"
                class="font-num text-warning"
                :title="`日用量上限：${fmtNumber(resource.constraint.maxUsage, 2)} ${resource.unit}/天`"
              >
                {{ fmtNumber(resource.constraint.maxUsage, 2) }}
              </span>
              <span v-else class="text-fg-subtle">—</span>
            </td>

            <!-- 操作 -->
            <td class="text-center whitespace-nowrap">
              <div class="flex items-center justify-center gap-1">
                <button
                  type="button"
                  class="action-text"
                  title="编辑"
                  @click="emit('edit', resource)"
                >
                  编辑
                </button>
                <button
                  type="button"
                  class="action-text action-delete"
                  title="删除"
                  @click="emit('delete', resource)"
                >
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
          title="暂无资源"
          description="该分类下还没有添加资源"
          icon="inventory_2"
        />
      </tbody>
    </table>
  </div>
</template>
