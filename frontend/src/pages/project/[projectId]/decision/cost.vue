<script setup lang="ts">
/**
 * 决策工具 · 成本管理展示看板
 *
 * 展示：项目基本信息、项目成本构成饼状图（按楼栋、按工序、按材料、按运输）、
 * 随着碳汇价格 / 资金利率 / 运营管理费率增加的多目标方案选择结果。
 */
import { computed, ref } from 'vue'
import VChart from 'vue-echarts'
import { use } from 'echarts/core'
import { PieChart } from 'echarts/charts'
import { LegendComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import PageHead from '@/components/common/PageHead.vue'
import SegmentControl, { type SegmentOption } from '@/components/common/SegmentControl.vue'
import ChartEmptyState from '@/components/common/ChartEmptyState.vue'
import TagPieChartCard from '@/components/chart/TagPieChartCard.vue'
import DecisionProjectInfo from '@/components/decision/DecisionProjectInfo.vue'
import SensitivityChart from '@/components/decision/SensitivityChart.vue'
import { useDecisionCostComposition, type DecisionScope } from '@/composables/useDecisionApi'
import { useChartApi } from '@/composables/useChartApi'
import { SENSITIVITY_TITLE } from '@/utils/decision'
import { fmtNumber } from '@/utils/format'
import { getSliceColor, getThemeColors, withOpacity } from '@/utils/themeColors'
import type { DecisionSliceItem } from '@/client/types.gen'

use([PieChart, TooltipComponent, LegendComponent, CanvasRenderer])

definePage({
  meta: {
    title: '成本管理展示看板',
    icon: 'payments',
    showInNav: true,
    parentName: '/project/[projectId]/decision',
    navOrder: 3,
  },
})

const scope = ref<DecisionScope>('ALL')
const scopeOptions: SegmentOption<DecisionScope>[] = [
  { value: 'ALL', label: '全部', icon: 'layers' },
  { value: 'ACTUAL', label: '实际', icon: 'fact_check' },
  { value: 'PLANNED', label: '计划', icon: 'event_note' },
]

const { data, isLoading, error } = useDecisionCostComposition(scope)
const { charts } = useChartApi()
const costStageChart = computed(
  () => charts.value.find((c) => c.name.includes('成本阶段占比')) ?? null,
)

function topItems(items: DecisionSliceItem[] | undefined, limit = 8): DecisionSliceItem[] {
  const rows = [...(items ?? [])].filter((i) => i.value > 0).sort((a, b) => b.value - a.value)
  if (rows.length <= limit) return rows
  const top = rows.slice(0, limit)
  const rest = rows.slice(limit).reduce((s, i) => s + i.value, 0)
  if (rest > 0) top.push({ name: '其他', value: rest })
  return top
}

function costPieOption(items: DecisionSliceItem[]) {
  const C = getThemeColors()
  return {
    backgroundColor: 'transparent',
    tooltip: {
      trigger: 'item' as const,
      backgroundColor: withOpacity(C.surfaceDeep, 0.95),
      borderColor: withOpacity(C.primary, 0.3),
      textStyle: { color: C.baseContent },
      formatter: (p: { name: string; value: number; percent: number }) =>
        `${p.name}<br/>${fmtNumber(p.value / 10000, 2)} 万元 · ${p.percent}%`,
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
        data: items.map((d, i) => ({
          name: d.name,
          value: Math.round(d.value),
          itemStyle: { color: getSliceColor(i) },
        })),
      },
    ],
  }
}

const panels = computed(() => [
  { key: 'byBuilding', title: '按楼栋', items: topItems(data.value?.byBuilding, 10) },
  { key: 'byProcess', title: '按工序', items: topItems(data.value?.byProcess, 10) },
  { key: 'byMaterial', title: '按材料', items: topItems(data.value?.byMaterial, 10) },
  { key: 'byTransport', title: '按运输', items: topItems(data.value?.byTransport, 10) },
])
</script>

<template>
  <div class="h-full flex flex-col gap-4 overflow-y-auto">
    <PageHead
      title="成本管理展示看板"
      subtitle="项目基本信息 · 成本构成饼状图 · 碳汇价格 / 资金利率 / 运营管理费率敏感性"
    >
      <SegmentControl v-model="scope" :options="scopeOptions" size="sm" />
    </PageHead>

    <DecisionProjectInfo />

    <div v-if="costStageChart" class="grid grid-cols-1 xl:grid-cols-2 gap-4">
      <TagPieChartCard :chart="costStageChart" metric="cost" :usage-type="scope" />
    </div>

    <div v-if="isLoading && !data" class="skeleton h-64 rounded-lg" />
    <div v-else-if="error && !data" class="panel p-6 text-center text-sm text-error">
      成本构成加载失败
    </div>
    <div v-else class="grid grid-cols-1 md:grid-cols-2 gap-4 items-start">
      <section v-for="panel in panels" :key="panel.key" class="panel p-4 flex flex-col gap-3">
        <h2 class="section-title">成本构成饼状图 · {{ panel.title }}</h2>
        <div v-if="panel.items.length > 0" class="h-64">
          <VChart :option="costPieOption(panel.items)" autoresize class="w-full h-full" />
        </div>
        <ChartEmptyState
          v-else
          icon="pie_chart"
          :title="`暂无${panel.title}成本数据`"
          description="该口径下相关资源单价为 0 或无用量"
        />
      </section>
    </div>

    <div class="flex flex-col gap-4">
      <SensitivityChart
        v-for="kind in (['carbon_price', 'irr', 'management_rate'] as const)"
        :key="kind"
        :kind="kind"
        :title="SENSITIVITY_TITLE[kind] ?? '敏感性分析'"
        description="按工期、成本、碳排放等权归一化综合评分选出方案：碳价折算入成本，利率重算现值成本，运营管理费率重算管理费现值"
      />
    </div>
  </div>
</template>
