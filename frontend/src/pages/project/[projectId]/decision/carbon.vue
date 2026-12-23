<script setup lang="ts">
/**
 * 决策工具 · 碳排放数据展示看板
 *
 * 展示：项目基本信息、碳排放构成（工序）、项目累计碳排放数值及趋势曲线
 * （材料生产/运输/施工建造）、项目综合指标及项目横向对比、能碳趋势
 * （水/电/生物能）、材料/运输/施工建造碳排放占比饼图、机械碳排放
 * （电动/燃油/其他）、三个碳排构成饼图、减碳措施及效果展示。
 */
import { computed, ref } from 'vue'
import { useQuery } from '@pinia/colada'
import VChart from 'vue-echarts'
import { use } from 'echarts/core'
import { BarChart, LineChart, PieChart } from 'echarts/charts'
import { GridComponent, LegendComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import PageHead from '@/components/common/PageHead.vue'
import SegmentControl, { type SegmentOption } from '@/components/common/SegmentControl.vue'
import StatCard from '@/components/common/StatCard.vue'
import ChartEmptyState from '@/components/common/ChartEmptyState.vue'
import TagPieChartCard from '@/components/chart/TagPieChartCard.vue'
import DecisionProjectInfo from '@/components/decision/DecisionProjectInfo.vue'
import DecisionIndicatorPanel from '@/components/decision/DecisionIndicatorPanel.vue'
import { useCarbonStats } from '@/composables/useCarbonStats'
import {
  useDecisionMachinery,
  useDecisionTasks,
  type DecisionScope,
} from '@/composables/useDecisionApi'
import { useChartApi } from '@/composables/useChartApi'
import { usePlanApi } from '@/composables/usePlanApi'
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
import { getSliceColor, getThemeColors, withOpacity } from '@/utils/themeColors'
import type { MeasureResp, ResourceResp } from '@/client/types.gen'

use([BarChart, LineChart, PieChart, GridComponent, TooltipComponent, LegendComponent, CanvasRenderer])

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
  return [...actualStats.periodItems.value, ...plannedStats.periodItems.value]
})

function stageOfItem(item: { resourceName: string; category: string }): StageKey | null {
  const st = usageStageOf(item.resourceName, item.category as never)
  if (st === 'production' || st === 'transport' || st === 'construction') return st
  return null
}

const STAGES: StageKey[] = ['production', 'transport', 'construction']
const STAGE_COLOR: Record<StageKey, string> = {
  production: getThemeColors().cyan,
  transport: getThemeColors().emerald,
  construction: getThemeColors().violet,
}

// ─── 碳排放构成（工序） ─────────────────────────────────────
const tasksQuery = useDecisionTasks(scope)
const taskPieData = computed(() => {
  const items = tasksQuery.items.value
    .filter((t) => t.emission > 0)
    .sort((a, b) => b.emission - a.emission)
  if (items.length === 0) return []
  const top = items.slice(0, 8).map((t) => ({
    name: t.category,
    value: Math.round(t.emission),
  }))
  const rest = items.slice(8).reduce((s, t) => s + t.emission, 0)
  if (rest > 0) top.push({ name: '其他', value: Math.round(rest) })
  return top
})

function pieOption(data: Array<{ name: string; value: number }>, unit = 'tCO₂e') {
  const C = getThemeColors()
  return {
    backgroundColor: 'transparent',
    tooltip: {
      trigger: 'item' as const,
      backgroundColor: withOpacity(C.surfaceDeep, 0.95),
      borderColor: withOpacity(C.primary, 0.3),
      textStyle: { color: C.baseContent },
      formatter: (p: { name: string; value: number; percent: number }) =>
        `${p.name}<br/>${fmtNumber(p.value / 1000, 2)} ${unit} · ${p.percent}%`,
    },
    legend: {
      type: 'scroll' as const,
      bottom: 0,
      textStyle: { fontSize: 10, color: withOpacity(C.baseContent, 0.7) },
      pageTextStyle: { color: withOpacity(C.baseContent, 0.7) },
    },
    series: [
      {
        type: 'pie' as const,
        radius: ['36%', '62%'],
        center: ['50%', '44%'],
        avoidLabelOverlap: true,
        label: { show: false },
        data: data.map((d, i) => ({
          name: d.name,
          value: d.value,
          itemStyle: { color: getSliceColor(i) },
        })),
      },
    ],
  }
}

const taskPieOption = computed(() => (taskPieData.value.length ? pieOption(taskPieData.value) : {}))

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

const stageShareData = computed(() =>
  STAGES.map((st) => ({ name: STAGE_LABEL[st], value: Math.round(stageTotals.value[st]) })).filter(
    (d) => d.value > 0,
  ),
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
    const top = sorted.slice(0, 6).map(([name, value]) => ({ name, value: Math.round(value) }))
    const rest = sorted.slice(6).reduce((s, [, v]) => s + v, 0)
    if (rest > 0) top.push({ name: '其他', value: Math.round(rest) })
    return { stage: st, label: STAGE_LABEL[st], data: top, option: top.length ? pieOption(top) : {} }
  }),
)

// ─── 累计碳排放趋势（按三阶段累计） ───────────────────────
const cumulativeSeries = computed(() => {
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
  let acc = { production: 0, transport: 0, construction: 0 }
  const rows = months.map((month) => {
    const v = map.get(month)!
    acc = {
      production: acc.production + v.production,
      transport: acc.transport + v.transport,
      construction: acc.construction + v.construction,
    }
    return {
      month,
      production: acc.production / 1000,
      transport: acc.transport / 1000,
      construction: acc.construction / 1000,
    }
  })
  return rows
})

const cumulativeOption = computed(() => {
  const C = getThemeColors()
  const rows = cumulativeSeries.value
  if (rows.length === 0) return {}
  const line = (
    name: string,
    key: StageKey,
    color: string,
  ) => ({
    name,
    type: 'line' as const,
    smooth: true,
    symbolSize: 5,
    lineStyle: { width: 2, color },
    itemStyle: { color },
    emphasis: {
      lineStyle: { width: 2, color },
      itemStyle: { color },
    },
    areaStyle: { color: withOpacity(color, 0.1) },
    data: rows.map((r) => Math.round(r[key] * 100) / 100),
  })
  return {
    backgroundColor: 'transparent',
    grid: { left: 56, right: 20, top: 36, bottom: 28 },
    tooltip: {
      trigger: 'axis' as const,
      backgroundColor: withOpacity(C.surfaceDeep, 0.95),
      borderColor: withOpacity(C.primary, 0.3),
      textStyle: { color: C.baseContent },
      valueFormatter: (v: number) => `${fmtNumber(v, 2)} tCO₂e`,
    },
    legend: {
      top: 0,
      textStyle: { color: withOpacity(C.baseContent, 0.75), fontSize: 11 },
    },
    xAxis: {
      type: 'category' as const,
      data: rows.map((r) => r.month),
      axisLabel: { color: withOpacity(C.baseContent, 0.65), fontSize: 11 },
      axisLine: { lineStyle: { color: withOpacity(C.label, 0.3) } },
    },
    yAxis: {
      type: 'value' as const,
      name: 'tCO₂e',
      nameTextStyle: { color: withOpacity(C.baseContent, 0.55) },
      axisLabel: { color: withOpacity(C.baseContent, 0.65) },
      splitLine: { lineStyle: { color: withOpacity(C.label, 0.15) } },
    },
    series: [
      line('材料生产（累计）', 'production', STAGE_COLOR.production),
      line('运输（累计）', 'transport', STAGE_COLOR.transport),
      line('施工建造（累计）', 'construction', STAGE_COLOR.construction),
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
const hasEnergy = computed(() => energyRows.value.some((r) => r.water || r.electricity || r.biomass))
const energyOption = computed(() => {
  const C = getThemeColors()
  const rows = energyRows.value
  if (rows.length === 0) return {}
  const colors: Record<EnergyKind, string> = {
    water: C.blue,
    electricity: C.amber,
    biomass: C.green,
  }
  return {
    backgroundColor: 'transparent',
    grid: { left: 56, right: 20, top: 36, bottom: 28 },
    tooltip: {
      trigger: 'axis' as const,
      backgroundColor: withOpacity(C.surfaceDeep, 0.95),
      borderColor: withOpacity(C.primary, 0.3),
      textStyle: { color: C.baseContent },
      valueFormatter: (v: number) => `${fmtNumber(v, 2)} tCO₂e`,
    },
    legend: { top: 0, textStyle: { color: withOpacity(C.baseContent, 0.75), fontSize: 11 } },
    xAxis: {
      type: 'category' as const,
      data: rows.map((r) => r.month),
      axisLabel: { color: withOpacity(C.baseContent, 0.65), fontSize: 11 },
      axisLine: { lineStyle: { color: withOpacity(C.label, 0.3) } },
    },
    yAxis: {
      type: 'value' as const,
      name: 'tCO₂e',
      nameTextStyle: { color: withOpacity(C.baseContent, 0.55) },
      axisLabel: { color: withOpacity(C.baseContent, 0.65) },
      splitLine: { lineStyle: { color: withOpacity(C.label, 0.15) } },
    },
    series: ENERGY_KINDS.map((kind) => ({
      name: ENERGY_LABEL[kind],
      type: 'line' as const,
      smooth: true,
      symbolSize: 5,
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

// ─── 机械碳排放（电动 / 燃油 / 其他） ─────────────────────
const machineryQuery = useDecisionMachinery(scope)
const machineryRows = computed(() => machineryQuery.items.value)
const machineryOption = computed(() => {
  const C = getThemeColors()
  const rows = machineryRows.value
  if (rows.length === 0) return {}
  return {
    backgroundColor: 'transparent',
    grid: { left: 60, right: 24, top: 24, bottom: 30 },
    tooltip: {
      trigger: 'axis' as const,
      axisPointer: { type: 'shadow' as const },
      backgroundColor: withOpacity(C.surfaceDeep, 0.95),
      borderColor: withOpacity(C.primary, 0.3),
      textStyle: { color: C.baseContent },
      formatter: (params: Array<{ dataIndex: number; value: number }>) => {
        const row = rows[params[0]?.dataIndex ?? 0]
        if (!row) return ''
        const top = row.resources
          .slice(0, 5)
          .map((r) => `${r.name}：${fmtNumber(r.emission / 1000, 2)} t`)
        return [
          `<b>${row.label}</b>`,
          `合计：${fmtNumber(row.emission / 1000, 2)} tCO₂e`,
          ...top,
        ].join('<br/>')
      },
    },
    xAxis: {
      type: 'category' as const,
      data: rows.map((r) => r.label),
      axisLabel: { color: withOpacity(C.baseContent, 0.7) },
      axisLine: { lineStyle: { color: withOpacity(C.label, 0.3) } },
    },
    yAxis: {
      type: 'value' as const,
      name: 'tCO₂e',
      nameTextStyle: { color: withOpacity(C.baseContent, 0.55) },
      axisLabel: { color: withOpacity(C.baseContent, 0.65) },
      splitLine: { lineStyle: { color: withOpacity(C.label, 0.15) } },
    },
    series: [
      {
        type: 'bar' as const,
        barMaxWidth: 42,
        itemStyle: {
          borderRadius: [4, 4, 0, 0],
          color: (p: { dataIndex: number }) => {
            const kind = rows[p.dataIndex]?.kind
            if (kind === 'electric') return C.cyan
            if (kind === 'fuel') return C.amber
            return C.label
          },
        },
        data: rows.map((r) => Math.round((r.emission / 1000) * 100) / 100),
      },
    ],
  }
})

// ─── 自定义图表：碳排放阶段占比（复用现有图表切片能力） ──
const { charts } = useChartApi()
const stageChart = computed(
  () => charts.value.find((c) => c.name.includes('碳排放阶段占比')) ?? null,
)
const stageShareOption = computed(() =>
  stageShareData.value.length ? pieOption(stageShareData.value) : {},
)

// ─── 减碳措施及效果展示 ────────────────────────────────────
const { measures, isLoadingMeasures } = usePlanApi()
const resourcesQuery = useQuery(() => ({
  ...listResourcesQuery({
    path: { project_id: currentProjectId.value! },
    query: { page: 1, per_page: FETCH_ALL_PAGE_SIZE },
  }),
  enabled: !!currentProjectId.value,
}))
const resourceNameById = computed(
  () => new Map((resourcesQuery.state.value?.data?.items ?? []).map((r: ResourceResp) => [r.id, r.name])),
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
      subtitle="碳排放构成 · 累计碳排放 · 综合指标 · 用能趋势 · 减碳措施"
    >
      <SegmentControl v-model="scope" :options="scopeOptions" size="sm" />
    </PageHead>

    <DecisionProjectInfo />

    <div class="grid grid-cols-1 xl:grid-cols-2 gap-4 items-start">
      <!-- 碳排放构成（工序） -->
      <section class="panel p-4 flex flex-col gap-3">
        <h2 class="section-title">碳排放构成（工序）</h2>
        <div v-if="tasksQuery.isLoading.value && taskPieData.length === 0" class="skeleton h-72 rounded-lg" />
        <div v-else-if="taskPieData.length > 0" class="h-72">
          <VChart :option="taskPieOption" autoresize class="w-full h-full" />
        </div>
        <ChartEmptyState
          v-else
          icon="pie_chart"
          title="暂无工序碳排放数据"
          description="请先录入资源用量"
        />
      </section>

      <!-- 累计碳排放数值及趋势 -->
      <section class="panel p-4 flex flex-col gap-3">
        <div class="flex items-baseline justify-between gap-3 flex-wrap">
          <h2 class="section-title">项目累计碳排放数值及趋势曲线图</h2>
          <div class="flex items-baseline gap-2">
            <span class="text-2xl font-bold font-num text-base-content">{{ fmtNumber(totalEmissionKg / 1000, 2) }}</span>
            <span class="text-xs text-fg-muted">tCO₂e（累计）</span>
          </div>
        </div>
        <div class="flex gap-4 flex-wrap text-xs">
          <span v-for="st in STAGES" :key="st" class="flex items-center gap-1.5">
            <i class="w-2.5 h-2.5 rounded-full inline-block" :style="{ background: STAGE_COLOR[st] }" />
            {{ STAGE_LABEL[st] }}：{{ fmtNumber(stageTotals[st] / 1000, 2) }} t
          </span>
        </div>
        <div v-if="cumulativeSeries.length > 0" class="h-72">
          <VChart :option="cumulativeOption" autoresize class="w-full h-full" />
        </div>
        <ChartEmptyState v-else icon="show_chart" title="暂无累计碳排放数据" />
      </section>
    </div>

    <!-- 项目综合指标及项目横向对比 -->
    <DecisionIndicatorPanel :scope="scope" />

    <div class="grid grid-cols-1 xl:grid-cols-2 gap-4 items-start">
      <!-- 能碳趋势（水、电、生物能） -->
      <section class="panel p-4 flex flex-col gap-3">
        <h2 class="section-title">能碳趋势曲线图（水、电、生物能）</h2>
        <div v-if="hasEnergy" class="h-64">
          <VChart :option="energyOption" autoresize class="w-full h-full" />
        </div>
        <ChartEmptyState
          v-else
          icon="bolt"
          title="暂无用水 / 用电 / 生物能数据"
          description="在项目信息中指定水电资源，或录入对应资源用量"
        />
      </section>

      <!-- 机械碳排放柱状图 -->
      <section class="panel p-4 flex flex-col gap-3">
        <h2 class="section-title">机械碳排放柱状图（电动机械、燃油机械）</h2>
        <div v-if="machineryRows.length > 0" class="h-64">
          <VChart :option="machineryOption" autoresize class="w-full h-full" />
        </div>
        <ChartEmptyState
          v-else
          icon="construction"
          title="暂无机械碳排放数据"
          description="请先录入机械类资源用量"
        />
      </section>
    </div>

    <div class="grid grid-cols-1 xl:grid-cols-2 gap-4 items-start">
      <!-- 材料、运输、施工建造碳排放占比饼状图（优先复用现有自定义图表） -->
      <div class="min-w-0">
        <TagPieChartCard
          v-if="stageChart"
          :chart="stageChart"
          metric="emission"
          :usage-type="scope"
        />
        <section v-else class="panel p-4 flex flex-col gap-3">
          <h2 class="section-title">材料、运输、施工建造碳排放占比饼状图</h2>
          <div v-if="stageShareData.length > 0" class="h-64">
            <VChart :option="stageShareOption" autoresize class="w-full h-full" />
          </div>
          <ChartEmptyState v-else icon="pie_chart" title="暂无碳排放数据" />
        </section>
      </div>

      <!-- 三个碳排构成的饼状图 -->
      <section class="panel p-4 flex flex-col gap-3">
        <h2 class="section-title">材料、运输、施工建造三个碳排构成的饼状图</h2>
        <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <div v-for="pie in stagePies" :key="pie.stage" class="min-w-0">
            <p class="text-xs font-medium text-fg-muted text-center">{{ pie.label }}</p>
            <div v-if="pie.data.length > 0" class="h-52">
              <VChart :option="pie.option" autoresize class="w-full h-full" />
            </div>
            <p v-else class="h-52 flex items-center justify-center text-xs text-fg-subtle">暂无数据</p>
          </div>
        </div>
      </section>
    </div>

    <!-- 减碳措施及效果展示 -->
    <section class="panel p-4 flex flex-col gap-3">
      <h2 class="section-title">减碳措施及效果展示</h2>
      <div v-if="isLoadingMeasures" class="skeleton h-24 rounded-lg" />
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
        <div class="overflow-x-auto">
          <table class="table table-sm">
            <thead>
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
                <td class="font-medium max-w-64 truncate">{{ measureName(m) }}</td>
                <td>{{ m.kind === 'ADD' ? '添加' : '替换' }}</td>
                <td>{{ m.status === 'PLANNED' ? '计划中' : m.status === 'IMPLEMENTED' ? '已实施' : '未实施' }}</td>
                <td class="table-num">{{ fmtNumber(m.estimatedSaving / 1000, 2) }}</td>
                <td class="table-num">{{ fmtNumber(m.actualSaving / 1000, 2) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>
      <ChartEmptyState
        v-else
        icon="energy_savings_leaf"
        title="暂无减碳措施"
        description="可在「计划编制」页添加低碳措施并查看效果"
      />
    </section>
  </div>
</template>
