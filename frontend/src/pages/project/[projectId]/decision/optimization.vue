<script setup lang="ts">
/**
 * 决策工具 · 多目标优化结果看板
 *
 * 展示：项目基本信息、碳排放/成本/工期最优及综合最优方案、
 * 综合最优成果与计划进度/实际进度月度碳排放/成本/进度对比、
 * 优化后项目综合指标及项目横向对比、多目标优化解集三维图/二维图。
 */
import { computed, ref } from 'vue'
import { useQuery } from '@pinia/colada'
import VChart from 'vue-echarts'
import { use } from 'echarts/core'
import { LineChart } from 'echarts/charts'
import { GridComponent, LegendComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import PageHead from '@/components/common/PageHead.vue'
import ChartEmptyState from '@/components/common/ChartEmptyState.vue'
import DecisionProjectInfo from '@/components/decision/DecisionProjectInfo.vue'
import DecisionIndicatorPanel from '@/components/decision/DecisionIndicatorPanel.vue'
import ParetoChart from '@/components/optimization/ParetoChart.vue'
import { useDecisionMonthlyCompare } from '@/composables/useDecisionApi'
import { useProjectContext } from '@/composables/useProjectContext'
import { listOptimizeRecordsQuery, listOptimizeRecordResultQuery } from '@/client/@pinia/colada.gen'
import { scoreSolutions } from '@/utils/paretoScore'
import { DEFAULT_PARETO_WEIGHTS } from '@/types/paretoWeights'
import { fmtNumber, fmtWanYuan } from '@/utils/format'
import { getThemeColors, withOpacity } from '@/utils/themeColors'
import type { OptimizeSolution } from '@/client/types.gen'

use([LineChart, GridComponent, TooltipComponent, LegendComponent, CanvasRenderer])

definePage({
  meta: {
    title: '多目标优化结果看板',
    icon: 'scatter_plot',
    showInNav: true,
    parentName: '/project/[projectId]/decision',
    navOrder: 4,
  },
})

const { currentProjectId } = useProjectContext()

// ─── 最新成功运行及帕累托解集 ──────────────────────────────
const runsQuery = useQuery(() => ({
  ...listOptimizeRecordsQuery({
    path: { project_id: currentProjectId.value! },
    query: { per_page: 50 },
  }),
  enabled: currentProjectId.value !== null,
}))
const latestRunId = computed<string | null>(() => {
  const runs = runsQuery.state.value?.data?.items ?? []
  const ok = runs
    .filter((r) => r.status === 'SUCCESS')
    .sort((a, b) => (b.createdAt ?? '').localeCompare(a.createdAt ?? ''))
  return ok[0]?.id ?? null
})

const solutionsQuery = useQuery(() => ({
  ...listOptimizeRecordResultQuery({
    path: { project_id: currentProjectId.value!, id: latestRunId.value ?? '' },
    query: { per_page: 1000 },
  }),
  enabled: currentProjectId.value !== null && latestRunId.value !== null,
}))
const solutions = computed<OptimizeSolution[]>(() => solutionsQuery.state.value?.data?.items ?? [])

const selectedSolutionId = ref<number | null>(null)

function modeCount(sol: OptimizeSolution) {
  const strategies = sol.strategies ?? []
  let accelerated = 0
  let lowCarbon = 0
  for (const st of strategies) {
    const mode = Number(st.mode)
    if (mode === 1 || mode === 3) accelerated += 1
    if (mode === 2 || mode === 3) lowCarbon += 1
  }
  return { accelerated, lowCarbon, total: strategies.length }
}

const solutionStats = computed(() => {
  const sols = solutions.value
  if (sols.length === 0) return null
  const minmax = (pick: (s: OptimizeSolution) => number) => {
    const vals = sols.map(pick)
    return { min: Math.min(...vals), max: Math.max(...vals) }
  }
  return {
    duration: minmax((s) => s.duration),
    cost: minmax((s) => s.cost),
    emission: minmax((s) => s.emission),
  }
})

const best = computed(() => {
  const sols = solutions.value
  if (sols.length === 0) return null
  const pick = (fn: (s: OptimizeSolution) => number) =>
    sols.reduce((a, b) => (fn(a) <= fn(b) ? a : b))
  return {
    emission: pick((s) => s.emission),
    cost: pick((s) => s.cost),
    duration: pick((s) => s.duration),
    comprehensive: scoreSolutions(sols, DEFAULT_PARETO_WEIGHTS)[0]?.solution ?? sols[0]!,
  }
})

const bestCards = computed(() => {
  const b = best.value
  if (!b) return []
  return [
    { key: 'emission', title: '碳排放最优', icon: 'eco', color: 'success', sol: b.emission },
    { key: 'cost', title: '成本最优', icon: 'payments', color: 'warning', sol: b.cost },
    { key: 'duration', title: '工期最优', icon: 'schedule', color: 'primary', sol: b.duration },
    { key: 'comprehensive', title: '综合最优（等权）', icon: 'star', color: 'info', sol: b.comprehensive },
  ] as const
})

// ─── 月度对比：综合最优 vs 计划进度 vs 实际进度 ────────────
const { months, isLoading: monthsLoading } = useDecisionMonthlyCompare({
  runId: () => latestRunId.value,
  solutionId: () => best.value?.comprehensive.id ?? null,
})

const hasActualUsage = computed(() =>
  months.value.some((m) => m.actual.emission > 0 || m.actual.cost > 0),
)

const C = getThemeColors()
const monthlyCharts = computed(() => {
  const rows = months.value
  if (rows.length === 0) return []
  const base = {
    backgroundColor: 'transparent',
    grid: { left: 60, right: 20, top: 36, bottom: 30 },
    legend: { top: 0, textStyle: { color: withOpacity(C.baseContent, 0.75), fontSize: 11 } },
    xAxis: {
      type: 'category' as const,
      data: rows.map((r) => r.month),
      axisLabel: { color: withOpacity(C.baseContent, 0.65), fontSize: 11 },
      axisLine: { lineStyle: { color: withOpacity(C.label, 0.3) } },
    },
    yAxis: {
      type: 'value' as const,
      axisLabel: { color: withOpacity(C.baseContent, 0.65) },
      splitLine: { lineStyle: { color: withOpacity(C.label, 0.15) } },
    },
    tooltip: {
      trigger: 'axis' as const,
      backgroundColor: withOpacity(C.surfaceDeep, 0.95),
      borderColor: withOpacity(C.primary, 0.3),
      textStyle: { color: C.baseContent },
    },
  }
  const seriesSpec = [
    { name: '综合最优', key: 'optimal' as const, color: C.violet },
    { name: '计划进度', key: 'planned' as const, color: C.blue },
    { name: '实际进度', key: 'actual' as const, color: C.success },
  ]
  const build = (
    title: string,
    unit: string,
    pick: (v: { emission: number; cost: number; progress: number }) => number,
    fmt: (v: number) => string,
    digits: number,
    includeActual = true,
  ) => ({
    title,
    unit,
    option: {
      ...base,
      tooltip: { ...base.tooltip, valueFormatter: (v: number) => fmt(v) },
      series: seriesSpec.filter((s) => includeActual || s.key !== 'actual').map((s) => ({
        name: s.name,
        type: 'line' as const,
        smooth: true,
        symbolSize: 4,
        lineStyle: { width: 2, color: s.color, type: s.key === 'planned' ? ('dashed' as const) : ('solid' as const) },
        itemStyle: { color: s.color },
        emphasis: {
          lineStyle: {
            width: 2,
            color: s.color,
            type: s.key === 'planned' ? ('dashed' as const) : ('solid' as const),
          },
          itemStyle: { color: s.color },
        },
        data: rows.map((r) => {
          const v = pick(r[s.key])
          return Math.round(v * 10 ** digits) / 10 ** digits
        }),
      })),
    },
  })
  return [
    build(
      '月度碳排放对比',
      'tCO₂e',
      (v) => v.emission / 1000,
      (v) => `${fmtNumber(v, 2)} tCO₂e`,
      2,
      hasActualUsage.value,
    ),
    build(
      '月度成本对比',
      '万元',
      (v) => v.cost / 10000,
      (v) => `${fmtNumber(v, 2)} 万元`,
      1,
      hasActualUsage.value,
    ),
    build(
      '月度累计进度对比',
      '%',
      (v) => v.progress,
      (v) => `${fmtNumber(v, 1)}%`,
      1,
    ),
  ]
})
</script>

<template>
  <div class="h-full flex flex-col gap-4 overflow-y-auto">
    <PageHead
      title="多目标优化结果看板"
      subtitle="项目基本信息 · 最优方案 · 月度对比 · 优化后指标 · 帕累托解集三维/二维图"
    />

    <DecisionProjectInfo />

    <div v-if="runsQuery.asyncStatus.value === 'loading' && solutions.length === 0" class="skeleton h-32 rounded-lg" />
    <ChartEmptyState
      v-else-if="solutions.length === 0"
      icon="scatter_plot"
      title="暂无优化结果"
      description="请在「多目标优化分析 → 优化结果」页完成一次优化运行"
    />
    <template v-else>
      <!-- 最优方案展示 -->
      <section class="panel p-4">
        <div class="flex items-center justify-between gap-3 flex-wrap mb-3">
          <h2 class="section-title !mb-0">碳排放最优 / 成本最优 / 工期最优结果展示</h2>
          <div class="flex items-center gap-3 flex-wrap text-[11px] text-fg-subtle">
            <span v-if="solutionStats">
              工期 {{ fmtNumber(solutionStats.duration.min, 0) }}–{{ fmtNumber(solutionStats.duration.max, 0) }} 天 ·
              成本 {{ fmtNumber(solutionStats.cost.min / 10000, 0) }}–{{ fmtNumber(solutionStats.cost.max / 10000, 0) }} 万元 ·
              碳排 {{ fmtNumber(solutionStats.emission.min / 1000, 0) }}–{{ fmtNumber(solutionStats.emission.max / 1000, 0) }} t
            </span>
            <span v-if="latestRunId" class="font-mono">
              #{{ latestRunId.slice(0, 8) }} · 解集 {{ solutions.length }} 个
            </span>
          </div>
        </div>
        <div class="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3">
          <div
            v-for="card in bestCards"
            :key="card.key"
            class="rounded-lg border border-base-content/10 p-3"
            :class="card.key === 'comprehensive' ? 'bg-primary/5' : 'bg-base-content/2'"
          >
            <div class="flex items-center gap-2 mb-2">
              <span
                class="material-symbols-outlined icon-sm"
                :class="{
                  'text-success': card.color === 'success',
                  'text-warning': card.color === 'warning',
                  'text-primary': card.color === 'primary',
                  'text-info': card.color === 'info',
                }"
              >{{ card.icon }}</span>
              <span class="text-sm font-semibold">{{ card.title }}</span>
              <span class="ml-auto text-xs font-mono text-fg-subtle">#{{ card.sol.id }}</span>
            </div>
            <div class="space-y-1 text-xs">
              <div class="flex justify-between">
                <span class="text-fg-muted">成本</span>
                <span class="font-num">{{ fmtWanYuan(card.sol.cost) }} 万元</span>
              </div>
              <div class="flex justify-between">
                <span class="text-fg-muted">碳排放</span>
                <span class="font-num">{{ fmtNumber(card.sol.emission / 1000, 2) }} tCO₂e</span>
              </div>
              <div class="flex justify-between">
                <span class="text-fg-muted">工期</span>
                <span class="font-num">{{ fmtNumber(card.sol.duration, 1) }} 天</span>
              </div>
              <div class="flex justify-between">
                <span class="text-fg-muted">峰值人数</span>
                <span class="font-num">{{ fmtNumber(card.sol.peakPersonnel, 0) }} 人</span>
              </div>
              <div
                v-if="modeCount(card.sol).total > 0"
                class="flex justify-between pt-1 mt-1 border-t border-base-content/10 text-[11px] text-fg-subtle"
              >
                <span>加速 {{ modeCount(card.sol).accelerated }} 项</span>
                <span>低碳 {{ modeCount(card.sol).lowCarbon }} 项</span>
              </div>
            </div>
          </div>
        </div>
      </section>

      <!-- 月度对比 -->
      <section class="panel p-4 flex flex-col gap-3">
        <div class="flex items-center justify-between gap-3 flex-wrap">
          <h2 class="section-title">综合最优成果与计划进度、实际进度月度对比</h2>
          <div class="flex items-center gap-3 flex-wrap">
            <span v-if="!hasActualUsage" class="text-[11px] text-fg-subtle">
              暂无实际用量，碳排/成本仅显示综合最优与计划
            </span>
            <span v-if="best" class="text-[11px] font-mono text-fg-subtle">
              综合最优方案 #{{ best.comprehensive.id }}（不分楼栋，只看工序）
            </span>
          </div>
        </div>
        <div v-if="monthsLoading && months.length === 0" class="skeleton h-56 rounded-lg" />
        <ChartEmptyState v-else-if="monthlyCharts.length === 0" icon="bar_chart" title="暂无月度对比数据" />
        <div v-else class="grid grid-cols-1 xl:grid-cols-3 gap-4 items-start">
          <div v-for="chart in monthlyCharts" :key="chart.title" class="min-w-0">
            <h3 class="text-xs font-medium text-fg-muted mb-1">{{ chart.title }}（{{ chart.unit }}）</h3>
            <div class="h-64">
              <VChart :option="chart.option" autoresize class="w-full h-full" />
            </div>
          </div>
        </div>
      </section>

      <!-- 优化后综合指标及横向对比 -->
      <DecisionIndicatorPanel
        title="优化后的项目综合指标及项目横向对比"
        scope="ALL"
        :run-id="latestRunId"
        :solution-id="best?.comprehensive.id ?? null"
      />

      <!-- 帕累托解集三维/二维图 -->
      <div class="min-h-96">
        <ParetoChart v-model:selected-id="selectedSolutionId" :solutions="solutions" />
      </div>
    </template>
  </div>
</template>
