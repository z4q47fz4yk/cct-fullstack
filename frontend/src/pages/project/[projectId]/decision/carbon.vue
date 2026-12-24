<script setup lang="ts">
/**
 * 决策工具 · 碳排放数据展示看板
 *
 * 布局按 12 栅格组织：工序构成 + 月度/累计趋势 → 阶段占比与阶段构成
 * → 机械 Top + 能碳趋势 → 综合指标横向对比 → 减碳措施。
 * 所有卡片使用等高行与统一标题层级，避免左右分栏高度失衡。
 */
import { computed, ref } from 'vue'
import { useQuery } from '@pinia/colada'
import VChart from 'vue-echarts'
import { use } from 'echarts/core'
import { BarChart, LineChart } from 'echarts/charts'
import { GridComponent, LegendComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import PageHead from '@/components/common/PageHead.vue'
import SegmentControl, { type SegmentOption } from '@/components/common/SegmentControl.vue'
import StatCard from '@/components/common/StatCard.vue'
import ChartEmptyState from '@/components/common/ChartEmptyState.vue'
import DecisionProjectInfo from '@/components/decision/DecisionProjectInfo.vue'
import DecisionIndicatorPanel from '@/components/decision/DecisionIndicatorPanel.vue'
import DonutBreakdown from '@/components/decision/DonutBreakdown.vue'
import HorizontalBars from '@/components/decision/HorizontalBars.vue'
import { useCarbonStats } from '@/composables/useCarbonStats'
import {
  useDecisionMachinery,
  useDecisionTasks,
  type DecisionScope,
} from '@/composables/useDecisionApi'
import { useMeasures } from '@/composables/usePlanApi'
import { useProjectContext } from '@/composables/useProjectContext'
import { FETCH_ALL_PAGE_SIZE } from '@/constants/pagination'
import { listResourcesQuery } from '@/client/@pinia/colada.gen'
import { usageStageOf } from '@/utils/usageStage'
import {
  ENERGY_LABEL,
  STAGE_LABEL,
  energyKindOf,
  type EnergyKind,
  type StageKey,
} from '@/utils/decision'
import { fmtNumber } from '@/utils/format'
import { getThemeColors, withOpacity } from '@/utils/themeColors'
import type { MeasureResp, ResourceResp } from '@/client/types.gen'

use([BarChart, LineChart, GridComponent, TooltipComponent, LegendComponent, CanvasRenderer])

definePage({
  meta: {
    title: '碳排放数据展示看板',
    icon: 'co2',
    showInNav: true,
    parentName: '/project/[projectId]/decision',
    navOrder: 1,
  },
})

const { currentProjectId } = useProjectContext()
const scope = ref<DecisionScope>('ALL')
const scopeOptions: SegmentOption<DecisionScope>[] = [
  { value: 'ALL', label: '全部', icon: 'layers' },
  { value: 'ACTUAL', label: '实际', icon: 'fact_check' },
  { value: 'PLANNED', label: '计划', icon: 'event_note' },
]

// ─── 碳排统计（ACTUAL / PLANNED 两口径，前端按 scope 合并） ───
const actualStats = useCarbonStats({ usageType: 'ACTUAL' })
const plannedStats = useCarbonStats({ usageType: 'PLANNED' })
const carbonItems = computed(() => {
  if (scope.value === 'ACTUAL') return actualStats.periodItems.value
  if (scope.value === 'PLANNED') return plannedStats.periodItems.value
  // ALL 口径与后端保持一致：同一资源优先取实际（实际用量覆盖其完整时间线），
  // 仅当该资源没有实际用量时才回退计划，避免按月份合并把同一消耗重复累计。
  const actualItems = actualStats.periodItems.value
  const actualResourceIds = new Set(actualItems.map((it) => it.resourceId))
  const plannedFallback = plannedStats.periodItems.value.filter(
    (it) => !actualResourceIds.has(it.resourceId),
  )
  return [...actualItems, ...plannedFallback]
})

function stageOfItem(item: { resourceName: string; category: string }): StageKey | null {
  const st = usageStageOf(item.resourceName, item.category as never)
  if (st === 'production' || st === 'transport' || st === 'construction') return st
  return null
}

const STAGES: StageKey[] = ['production', 'transport', 'construction']
const STAGE_COLOR = computed<Record<StageKey, string>>(() => {
  const C = getThemeColors()
  return { production: C.cyan, transport: C.emerald, construction: C.violet }
})

// ─── 碳排放构成（工序） ─────────────────────────────────────
const tasksQuery = useDecisionTasks(scope)
const processItems = computed(() =>
  tasksQuery.items.value
    .filter((t) => t.emission > 0)
    .map((t) => ({ name: t.category, value: t.emission })),
)

// ─── 阶段占比 & 三个阶段构成 ──────────────────────────────
const stageTotals = computed<Record<StageKey, number>>(() => {
  const sums: Record<StageKey, number> = { production: 0, transport: 0, construction: 0 }
  for (const it of carbonItems.value) {
    const st = stageOfItem(it)
    if (st) sums[st] += it.emission
  }
  return sums
})
const totalEmissionKg = computed(
  () => stageTotals.value.production + stageTotals.value.transport + stageTotals.value.construction,
)

const stageShareItems = computed(() =>
  STAGES.map((st) => ({
    name: STAGE_LABEL[st],
    value: stageTotals.value[st],
    color: STAGE_COLOR.value[st],
  })).filter((d) => d.value > 0),
)

const stagePies = computed(() =>
  STAGES.map((st) => {
    const byRes = new Map<string, number>()
    for (const it of carbonItems.value) {
      if (stageOfItem(it) !== st) continue
      byRes.set(it.resourceName, (byRes.get(it.resourceName) ?? 0) + it.emission)
    }
    const sorted = Array.from(byRes.entries())
      .filter(([, v]) => v > 0)
      .sort((a, b) => b[1] - a[1])
    const data = sorted.map(([name, value]) => ({ name, value }))
    return { stage: st, label: STAGE_LABEL[st], data }
  }),
)

// ─── 月度碳排放构成 + 累计趋势（组合图） ──────────────────
const monthlySeries = computed(() => {
  const map = new Map<string, Record<StageKey, number>>()
  for (const it of carbonItems.value) {
    const st = stageOfItem(it)
    if (!st) continue
    const key = it.period.slice(0, 7)
    const entry = map.get(key) ?? { production: 0, transport: 0, construction: 0 }
    entry[st] += it.emission
    map.set(key, entry)
  }
  const months = Array.from(map.keys()).sort()
  let acc = 0
  return months.map((month) => {
    const v = map.get(month)!
    const total = v.production + v.transport + v.construction
    acc += total
    return {
      month,
      production: v.production / 1000,
      transport: v.transport / 1000,
      construction: v.construction / 1000,
      cumulative: acc / 1000,
    }
  })
})

const trendOption = computed(() => {
  const C = getThemeColors()
  const rows = monthlySeries.value
  if (rows.length === 0) return {}
  const bar = (name: string, key: StageKey, color: string, stack: string) => ({
    name,
    type: 'bar' as const,
    stack,
    barMaxWidth: 26,
    itemStyle: { color, borderRadius: [2, 2, 0, 0] },
    emphasis: { itemStyle: { color } },
    data: rows.map((r) => Math.round(r[key] * 100) / 100),
  })
  return {
    backgroundColor: 'transparent',
    grid: { left: 58, right: 64, top: 40, bottom: 28 },
    tooltip: {
      trigger: 'axis' as const,
      backgroundColor: withOpacity(C.surfaceDeep, 0.95),
      borderColor: withOpacity(C.primary, 0.3),
      textStyle: { color: C.baseContent },
      valueFormatter: (v: number) => `${fmtNumber(v, 2)} tCO₂e`,
    },
    legend: {
      top: 0,
      itemWidth: 10,
      itemHeight: 8,
      textStyle: { color: withOpacity(C.baseContent, 0.75), fontSize: 11 },
    },
    xAxis: {
      type: 'category' as const,
      data: rows.map((r) => r.month),
      axisLabel: { color: withOpacity(C.baseContent, 0.65), fontSize: 10 },
      axisLine: { lineStyle: { color: withOpacity(C.label, 0.3) } },
    },
    yAxis: [
      {
        type: 'value' as const,
        name: '月度 tCO₂e',
        nameTextStyle: { color: withOpacity(C.baseContent, 0.5), fontSize: 10 },
        axisLabel: { color: withOpacity(C.baseContent, 0.65), fontSize: 10 },
        splitLine: { lineStyle: { color: withOpacity(C.label, 0.12) } },
      },
      {
        type: 'value' as const,
        name: '累计 tCO₂e',
        nameTextStyle: { color: withOpacity(C.baseContent, 0.5), fontSize: 10 },
        axisLabel: { color: withOpacity(C.baseContent, 0.65), fontSize: 10 },
        splitLine: { show: false },
      },
    ],
    series: [
      bar('材料生产', 'production', STAGE_COLOR.value.production, 'monthly'),
      bar('运输', 'transport', STAGE_COLOR.value.transport, 'monthly'),
      bar('施工建造', 'construction', STAGE_COLOR.value.construction, 'monthly'),
      {
        name: '累计排放',
        type: 'line' as const,
        yAxisIndex: 1,
        smooth: true,
        symbolSize: 4,
        lineStyle: { width: 2, color: C.primary },
        itemStyle: { color: C.primary },
        emphasis: {
          lineStyle: { width: 2, color: C.primary },
          itemStyle: { color: C.primary },
        },
        data: rows.map((r) => Math.round(r.cumulative * 100) / 100),
      },
    ],
  }
})

// ─── 能碳趋势（水 / 电 / 生物能） ─────────────────────────
const ENERGY_KINDS: EnergyKind[] = ['water', 'electricity', 'biomass']
const energyRows = computed(() => {
  const map = new Map<string, Record<EnergyKind, number>>()
  for (const it of carbonItems.value) {
    const kind = energyKindOf(it.resourceName, it.bucket)
    if (!kind) continue
    const key = it.period.slice(0, 7)
    const entry = map.get(key) ?? { water: 0, electricity: 0, biomass: 0 }
    entry[kind] += it.emission
    map.set(key, entry)
  }
  return Array.from(map.entries())
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([month, v]) => ({
      month,
      water: v.water / 1000,
      electricity: v.electricity / 1000,
      biomass: v.biomass / 1000,
    }))
})
const hasEnergy = computed(() =>
  energyRows.value.some((r) => r.water || r.electricity || r.biomass),
)
const energyOption = computed(() => {
  const C = getThemeColors()
  const rows = energyRows.value
  if (rows.length === 0) return {}
  const colors: Record<EnergyKind, string> = {
    water: C.blue,
    electricity: C.amber,
    biomass: C.green,
  }
  const maxElec = Math.max(0, ...rows.map((r) => r.electricity))
  const maxOther = Math.max(0, ...rows.map((r) => Math.max(r.water, r.biomass)))
  const dualAxis = maxOther > 0 && maxElec > maxOther * 4
  return {
    backgroundColor: 'transparent',
    grid: { left: 52, right: dualAxis ? 54 : 20, top: 40, bottom: 28 },
    tooltip: {
      trigger: 'axis' as const,
      backgroundColor: withOpacity(C.surfaceDeep, 0.95),
      borderColor: withOpacity(C.primary, 0.3),
      textStyle: { color: C.baseContent },
      valueFormatter: (v: number) => `${fmtNumber(v, 2)} tCO₂e`,
    },
    legend: {
      top: 0,
      itemWidth: 10,
      itemHeight: 8,
      textStyle: { color: withOpacity(C.baseContent, 0.75), fontSize: 11 },
    },
    xAxis: {
      type: 'category' as const,
      data: rows.map((r) => r.month),
      axisLabel: { color: withOpacity(C.baseContent, 0.65), fontSize: 10 },
      axisLine: { lineStyle: { color: withOpacity(C.label, 0.3) } },
    },
    yAxis: dualAxis
      ? [
          {
            type: 'value' as const,
            name: '用电 t',
            nameTextStyle: { color: withOpacity(C.baseContent, 0.5), fontSize: 10 },
            axisLabel: { color: withOpacity(C.baseContent, 0.65), fontSize: 10 },
            splitLine: { lineStyle: { color: withOpacity(C.label, 0.12) } },
          },
          {
            type: 'value' as const,
            name: '水/生物能 t',
            nameTextStyle: { color: withOpacity(C.baseContent, 0.5), fontSize: 10 },
            axisLabel: { color: withOpacity(C.baseContent, 0.65), fontSize: 10 },
            splitLine: { show: false },
          },
        ]
      : [
          {
            type: 'value' as const,
            name: 'tCO₂e',
            nameTextStyle: { color: withOpacity(C.baseContent, 0.5), fontSize: 10 },
            axisLabel: { color: withOpacity(C.baseContent, 0.65), fontSize: 10 },
            splitLine: { lineStyle: { color: withOpacity(C.label, 0.12) } },
          },
        ],
    series: ENERGY_KINDS.map((kind) => ({
      name: ENERGY_LABEL[kind],
      type: 'line' as const,
      smooth: true,
      symbolSize: 4,
      yAxisIndex: dualAxis && kind !== 'electricity' ? 1 : 0,
      lineStyle: { width: 2, color: colors[kind] },
      itemStyle: { color: colors[kind] },
      emphasis: {
        lineStyle: { width: 2, color: colors[kind] },
        itemStyle: { color: colors[kind] },
      },
      data: rows.map((r) => Math.round(r[kind] * 100) / 100),
    })),
  }
})

// ─── 机械碳排放（按能源类型分组，展示资源 Top 8） ────────
const machineryQuery = useDecisionMachinery(scope)
const machineryRows = computed(() => machineryQuery.items.value.filter((r) => r.emission > 0))
const machineryKindColor = computed<Record<string, string>>(() => {
  const C = getThemeColors()
  return { electric: C.cyan, fuel: C.amber, other: C.label }
})
const machineryItems = computed(() =>
  machineryRows.value.flatMap((row) =>
    row.resources
      .filter((r) => r.emission > 0)
      .map((r) => ({
        name: r.name,
        value: r.emission,
        color: machineryKindColor.value[row.kind],
      })),
  ),
)
const machineryKindTotals = computed(() =>
  machineryRows.value.map((row) => ({
    kind: row.kind,
    label: row.label,
    emission: row.emission,
    color: machineryKindColor.value[row.kind],
  })),
)

// ─── 减碳措施 ──────────────────────────────────────────────
const { measures, isLoadingMeasures } = useMeasures()
const resourcesQuery = useQuery(() => ({
  ...listResourcesQuery({
    path: { project_id: currentProjectId.value! },
    query: { page: 1, per_page: FETCH_ALL_PAGE_SIZE },
  }),
  enabled: !!currentProjectId.value,
}))
const resourceNameById = computed(
  () =>
    new Map(
      (resourcesQuery.state.value?.data?.items ?? []).map((r: ResourceResp) => [r.id, r.name]),
    ),
)
function measureName(m: MeasureResp): string {
  return m.resourceIds.map((id) => resourceNameById.value.get(id) ?? `资源#${id}`).join(' → ')
}
const measureTotals = computed(() => {
  let estimated = 0
  let actual = 0
  for (const m of measures.value) {
    estimated += m.estimatedSaving
    actual += m.actualSaving
  }
  return { estimated, actual }
})
</script>

<template>
  <div class="h-full flex flex-col gap-4 overflow-y-auto">
    <PageHead
      title="碳排放数据展示看板"
      subtitle="碳排放构成 · 月度与累计趋势 · 阶段构成 · 机械与能碳 · 综合指标 · 减碳措施"
    >
      <SegmentControl v-model="scope" :options="scopeOptions" size="sm" />
    </PageHead>

    <DecisionProjectInfo />

    <!-- 工序构成 + 月度/累计趋势 -->
    <div class="grid grid-cols-12 gap-4 items-stretch">
      <section class="panel p-4 flex flex-col gap-3 col-span-12 xl:col-span-4">
        <div class="flex items-center justify-between gap-2">
          <h2 class="section-title !mb-0">碳排放构成（工序）</h2>
          <span class="text-[11px] text-fg-subtle">
            {{ tasksQuery.items.value.length }} 类工序
          </span>
        </div>
        <div v-if="tasksQuery.isLoading.value && processItems.length === 0" class="skeleton h-64 rounded-lg" />
        <div v-else class="flex-1 flex items-center min-h-60">
          <DonutBreakdown
            :items="processItems"
            format="tons"
            :max-items="8"
            orientation="vertical"
            class="w-full"
          />
        </div>
      </section>

      <section class="panel p-4 flex flex-col gap-3 col-span-12 xl:col-span-8">
        <div class="flex items-baseline justify-between gap-3 flex-wrap">
          <h2 class="section-title !mb-0">月度碳排放构成与累计趋势</h2>
          <div class="flex items-baseline gap-2">
            <span class="text-2xl font-bold font-num text-base-content">
              {{ fmtNumber(totalEmissionKg / 1000, 2) }}
            </span>
            <span class="text-xs text-fg-muted">tCO₂e（累计）</span>
          </div>
        </div>
        <div class="flex gap-4 flex-wrap text-xs">
          <span v-for="st in STAGES" :key="st" class="flex items-center gap-1.5">
            <i class="w-2.5 h-2.5 rounded-full inline-block" :style="{ background: STAGE_COLOR[st] }" />
            {{ STAGE_LABEL[st] }}：{{ fmtNumber(stageTotals[st] / 1000, 2) }} t
          </span>
        </div>
        <div v-if="monthlySeries.length > 0" class="h-72">
          <VChart :option="trendOption" autoresize class="w-full h-full" />
        </div>
        <ChartEmptyState v-else icon="show_chart" title="暂无累计碳排放数据" />
      </section>
    </div>

    <!-- 阶段占比与三个阶段构成 -->
    <section class="panel p-4 flex flex-col gap-3">
      <div class="flex items-center justify-between gap-2 flex-wrap">
        <h2 class="section-title !mb-0">碳排放阶段占比与阶段构成</h2>
        <span class="text-[11px] text-fg-subtle">材料生产 / 运输 / 施工建造</span>
      </div>
      <div v-if="stageShareItems.length > 0" class="grid grid-cols-1 sm:grid-cols-2 2xl:grid-cols-4 gap-4 items-stretch">
        <div class="rounded-lg border border-base-content/10 p-3 flex flex-col gap-2">
          <p class="text-xs font-medium text-fg-muted">阶段占比</p>
          <DonutBreakdown
            :items="stageShareItems"
            format="tons"
            :total="totalEmissionKg"
            :max-items="3"
            size="sm"
            orientation="vertical"
          />
        </div>
        <div
          v-for="pie in stagePies"
          :key="pie.stage"
          class="rounded-lg border border-base-content/10 p-3 flex flex-col gap-2 min-w-0"
        >
          <p class="text-xs font-medium text-fg-muted">{{ pie.label }}构成</p>
          <DonutBreakdown
            :items="pie.data"
            format="tons"
            :max-items="5"
            size="sm"
            orientation="vertical"
          />
        </div>
      </div>
      <ChartEmptyState v-else icon="pie_chart" title="暂无碳排放数据" />
    </section>

    <!-- 机械 Top + 能碳趋势 -->
    <div class="grid grid-cols-12 gap-4 items-stretch">
      <section class="panel p-4 flex flex-col gap-3 col-span-12 xl:col-span-5">
        <div class="flex items-center justify-between gap-2 flex-wrap">
          <h2 class="section-title !mb-0">机械碳排放（按能源类型）</h2>
          <div class="flex gap-2 flex-wrap">
            <span
              v-for="row in machineryKindTotals"
              :key="row.kind"
              class="text-[11px] px-1.5 py-0.5 rounded bg-base-content/5 flex items-center gap-1"
            >
              <i class="w-2 h-2 rounded-full inline-block" :style="{ background: row.color }" />
              {{ row.label }} {{ fmtNumber(row.emission / 1000, 1) }} t
            </span>
          </div>
        </div>
        <div v-if="machineryItems.length > 0" class="flex-1">
          <HorizontalBars
            :items="machineryItems"
            format="tons"
            :max-items="10"
            :height="280"
            :label-width="148"
          />
        </div>
        <ChartEmptyState v-else icon="construction" title="暂无机械碳排放数据" />
      </section>

      <section class="panel p-4 flex flex-col gap-3 col-span-12 xl:col-span-7">
        <h2 class="section-title !mb-0">能碳趋势曲线（水、电、生物能）</h2>
        <div v-if="hasEnergy" class="h-72">
          <VChart :option="energyOption" autoresize class="w-full h-full" />
        </div>
        <ChartEmptyState
          v-else
          icon="bolt"
          title="暂无用水 / 用电 / 生物能数据"
          description="在项目信息中指定水电资源，或录入对应资源用量"
        />
      </section>
    </div>

    <!-- 项目综合指标及项目横向对比 -->
    <DecisionIndicatorPanel :scope="scope" />

    <!-- 减碳措施及效果展示（紧凑表格） -->
    <section class="panel p-4 flex flex-col gap-3">
      <div class="flex items-center justify-between gap-2 flex-wrap">
        <h2 class="section-title !mb-0">减碳措施及效果展示</h2>
        <span v-if="measures.length > 0" class="text-[11px] text-fg-subtle">
          预估节碳 {{ fmtNumber(measureTotals.estimated / 1000, 2) }} t ·
          实际节碳 {{ fmtNumber(measureTotals.actual / 1000, 2) }} t
        </span>
      </div>
      <div v-if="isLoadingMeasures" class="skeleton h-16 rounded-lg" />
      <template v-else-if="measures.length > 0">
        <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <StatCard
            label="预估节碳合计"
            :value="fmtNumber(measureTotals.estimated / 1000, 2)"
            unit="t"
            icon="eco"
            color="info"
            size="sm"
          />
          <StatCard
            label="实际节碳合计"
            :value="fmtNumber(measureTotals.actual / 1000, 2)"
            unit="t"
            icon="task_alt"
            color="success"
            size="sm"
          />
        </div>
        <div class="overflow-x-auto max-h-60">
          <table class="table table-sm">
            <thead class="sticky top-0 bg-base-100">
              <tr>
                <th>措施</th>
                <th>类型</th>
                <th>状态</th>
                <th class="table-num">预估节碳（t）</th>
                <th class="table-num">实际节碳（t）</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="m in measures" :key="m.id">
                <td class="font-medium max-w-64 truncate" :title="measureName(m)">{{ measureName(m) }}</td>
                <td>{{ m.kind === 'ADD' ? '添加' : '替换' }}</td>
                <td>{{ m.status === 'PLANNED' ? '计划中' : m.status === 'IMPLEMENTED' ? '已实施' : '未实施' }}</td>
                <td class="table-num">{{ fmtNumber(m.estimatedSaving / 1000, 2) }}</td>
                <td class="table-num">{{ fmtNumber(m.actualSaving / 1000, 2) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>
      <p v-else class="text-xs text-fg-subtle">
        暂无减碳措施，可在「计划编制」页添加低碳措施并查看效果。
      </p>
    </section>
  </div>
</template>
