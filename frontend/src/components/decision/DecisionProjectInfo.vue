<script setup lang="ts">
/**
 * 决策工具 · 项目基本信息卡片
 */
import { computed } from 'vue'
import { useProjectApi } from '@/composables/useProjectApi'
import { fmtNumber } from '@/utils/format'

const { project, isLoadingProject } = useProjectApi()

const STATUS_TEXT: Record<string, string> = {
  PLANNING: '计划中',
  CONSTRUCTION: '施工中',
  COMPLETED: '已完成',
}

const areaText = computed(() => {
  const p = project.value
  if (!p) return '—'
  const above = p.aboveground_building_area ?? 0
  const under = p.underground_building_area ?? 0
  if (p.building_area != null && p.building_area > 0) {
    return `${fmtNumber(p.building_area, 1)} m²`
  }
  if (above + under > 0) {
    return `${fmtNumber(above + under, 1)} m²（地上 ${fmtNumber(above, 1)} / 地下 ${fmtNumber(under, 1)}）`
  }
  return '—'
})

const locationText = computed(() => {
  const p = project.value
  if (!p) return '—'
  const parts = [p.province, p.city].filter((v): v is string => !!v)
  return parts.length > 0 ? parts.join(' ') : '—'
})

const rows = computed(() => {
  const p = project.value
  return [
    { label: '项目名称', value: p?.name || '—' },
    { label: '项目状态', value: STATUS_TEXT[p?.status ?? ''] ?? '—' },
    { label: '建设地点', value: locationText.value },
    { label: '建筑面积', value: areaText.value },
    { label: '计划开工日期', value: p?.planned_start_date || '—' },
    { label: '实际开工日期', value: p?.actual_start_date || '—' },
    { label: '计划竣工日期', value: p?.planned_completion_date || '—' },
    { label: '实际竣工日期', value: p?.actual_completion_date || '—' },
  ]
})
</script>

<template>
  <section class="panel p-4">
    <div class="flex items-center justify-between gap-3 mb-3">
      <h2 class="section-title">项目基本信息</h2>
      <span
        v-if="project?.is_active === false"
        class="text-xs px-2 py-0.5 rounded-full bg-base-300/60 text-fg-muted"
      >
        未激活
      </span>
    </div>
    <div v-if="isLoadingProject && !project" class="grid grid-cols-2 md:grid-cols-4 gap-3">
      <div v-for="i in 8" :key="i" class="skeleton h-12 rounded-lg" />
    </div>
    <div v-else class="grid grid-cols-2 md:grid-cols-4 gap-x-6 gap-y-3">
      <div v-for="row in rows" :key="row.label" class="min-w-0">
        <div class="text-[11px] text-fg-subtle">{{ row.label }}</div>
        <div class="text-sm font-medium text-base-content truncate mt-0.5" :title="row.value">
          {{ row.value }}
        </div>
      </div>
    </div>
  </section>
</template>
