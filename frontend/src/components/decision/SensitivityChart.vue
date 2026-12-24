<script setup lang="ts">
/**
 * 决策工具 · 成本敏感性分析图
 *
 * 展示随着参数（碳汇价格 / 资金利率 / 运营管理费率）增加，
 * 按等权综合评分选中的多目标方案及其成本、碳排放、工期变化。
 */
import { computed } from 'vue'
import VChart from 'vue-echarts'
import { use } from 'echarts/core'
import { LineChart } from 'echarts/charts'
import { GridComponent, LegendComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import ChartEmptyState from '@/components/common/ChartEmptyState.vue'
import { useDecisionSensitivity, type SensitivityKind } from '@/composables/useDecisionApi'
import { fmtNumber } from '@/utils/format'
import { getThemeColors, withOpacity } from '@/utils/themeColors'
import { fmtSensitivityValue } from '@/utils/decision'

use([LineChart, GridComponent, TooltipComponent, LegendComponent, CanvasRenderer])

const props = defineProps<{
  kind: SensitivityKind
  title: string
  description?: string
  runId?: string | null
  /** 紧凑模式：用于成本看板三列并排，缩短图表与表格高度 */
  compact?: boolean
}>()

const { data, points, isLoading, error } = useDecisionSensitivity(
  () => props.kind,
  () => props.runId ?? null,
)

const labels = computed(() => points.value.map((p) => fmtSensitivityValue(props.kind, p.value)))
const baseline = computed(() => data.value?.baselineValue ?? null)

const chartOption = computed(() => {
  const C = getThemeColors()
  const pts = points.value
  if (pts.length === 0) return {}
  const compact = props.compact === true
  return {
    backgroundColor: 'transparent',
    grid: compact
      ? { left: 48, right: 44, top: 34, bottom: 42 }
      : { left: 64, right: 64, top: 40, bottom: 32 },
    tooltip: {
      trigger: 'axis' as const,
      backgroundColor: withOpacity(C.surfaceDeep, 0.95),
      borderColor: withOpacity(C.primary, 0.3),
      textStyle: { color: C.baseContent },
      formatter: (params: Array<{ dataIndex: number }>) => {
        const idx = params[0]?.dataIndex ?? 0
        const p = pts[idx]
        if (!p) return ''
        return [
          `<b>${fmtSensitivityValue(props.kind, p.value)}</b>`,
          `选中方案：#${p.solutionId}`,
          `成本：${fmtNumber(p.cost / 10000, 2)} 万元`,
          `碳排放：${fmtNumber(p.emission / 1000, 2)} tCO₂e`,
          `工期：${fmtNumber(p.duration, 1)} 天`,
        ].join('<br/>')
      },
    },
    legend: {
      top: 0,
      itemWidth: 10,
      itemHeight: 8,
      textStyle: { color: withOpacity(C.baseContent, 0.75), fontSize: compact ? 10 : 11 },
    },
    xAxis: {
      type: 'category' as const,
      data: labels.value,
      axisLabel: {
        color: withOpacity(C.baseContent, 0.65),
        fontSize: compact ? 9 : 11,
        interval: 0,
        rotate: compact ? 35 : 0,
      },
      axisLine: { lineStyle: { color: withOpacity(C.label, 0.3) } },
    },
    yAxis: [
      {
        type: 'value' as const,
        name: '万元',
        nameTextStyle: { color: withOpacity(C.baseContent, 0.55), fontSize: compact ? 10 : 12 },
        axisLabel: { color: withOpacity(C.baseContent, 0.65), fontSize: compact ? 9 : 11 },
        splitLine: { lineStyle: { color: withOpacity(C.label, 0.15) } },
      },
      {
        type: 'value' as const,
        name: 'tCO₂e',
        nameTextStyle: { color: withOpacity(C.baseContent, 0.55), fontSize: compact ? 10 : 12 },
        axisLabel: { color: withOpacity(C.baseContent, 0.65), fontSize: compact ? 9 : 11 },
        splitLine: { show: false },
      },
    ],
    series: [
      {
        name: '成本（万元）',
        type: 'line' as const,
        smooth: true,
        symbolSize: 6,
        yAxisIndex: 0,
        lineStyle: { width: 2, color: C.primary },
        itemStyle: { color: C.primary },
        emphasis: {
          lineStyle: { width: 2, color: C.primary },
          itemStyle: { color: C.primary },
        },
        data: pts.map((p) => Math.round((p.cost / 10000) * 100) / 100),
      },
      {
        name: '碳排放（t）',
        type: 'line' as const,
        smooth: true,
        symbolSize: 6,
        yAxisIndex: 1,
        lineStyle: { width: 2, color: C.success, type: 'dashed' as const },
        itemStyle: { color: C.success },
        emphasis: {
          lineStyle: { width: 2, color: C.success, type: 'dashed' as const },
          itemStyle: { color: C.success },
        },
        data: pts.map((p) => Math.round((p.emission / 1000) * 100) / 100),
      },
    ],
  }
})
</script>

<template>
  <section class="panel p-4 flex flex-col gap-3 h-full">
    <div class="flex items-start justify-between gap-3 flex-wrap">
      <div class="min-w-0">
        <h3 class="text-sm font-semibold text-base-content">{{ title }}</h3>
        <p v-if="description" class="text-[11px] text-fg-subtle mt-1 leading-4">{{ description }}</p>
      </div>
      <span v-if="data?.runId" class="text-[11px] font-mono text-fg-subtle">
        基准 {{ fmtSensitivityValue(kind, data.baselineValue) }} · Run #{{ data.runId.slice(0, 8) }}
      </span>
    </div>

    <div v-if="isLoading && points.length === 0" class="skeleton h-56 rounded-lg" />
    <ChartEmptyState
      v-else-if="error && points.length === 0"
      icon="show_chart"
      title="敏感性分析加载失败"
    />
    <ChartEmptyState
      v-else-if="points.length === 0"
      icon="tune"
      title="暂无优化结果"
      description="请先在「优化结果」页完成一次优化运行"
    />
    <template v-else>
      <div :class="compact ? 'h-52' : 'h-64'">
        <VChart :option="chartOption" autoresize class="w-full h-full" />
      </div>
      <div v-if="compact" class="overflow-y-auto max-h-44 divide-y divide-base-content/5">
        <div
          v-for="p in points"
          :key="p.value"
          class="flex items-center gap-2 py-1 text-[10px] leading-4"
          :class="baseline != null && Math.abs(p.value - baseline) < 1e-12 ? 'bg-primary/5 px-1' : 'px-1'"
        >
          <span class="font-num text-fg-muted w-16 shrink-0 whitespace-nowrap">
            {{ fmtSensitivityValue(kind, p.value) }}
          </span>
          <span class="font-mono shrink-0">#{{ p.solutionId }}</span>
          <span class="font-num ml-auto whitespace-nowrap">
            {{ fmtNumber(p.cost / 10000, 1) }} 万元
          </span>
          <span class="font-num text-fg-subtle whitespace-nowrap">
            {{ fmtNumber(p.emission / 1000, 1) }} t · {{ fmtNumber(p.duration, 0) }} 天
          </span>
        </div>
      </div>
      <div v-else class="overflow-x-auto max-h-56">
        <table class="table table-sm">
          <thead>
            <tr>
              <th>参数值</th>
              <th>选中方案</th>
              <th class="table-num">成本（万元）</th>
              <th class="table-num">碳排放（t）</th>
              <th class="table-num">工期（天）</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="p in points"
              :key="p.value"
              :class="baseline != null && Math.abs(p.value - baseline) < 1e-12 ? 'bg-primary/5' : ''"
            >
              <td class="font-num">{{ fmtSensitivityValue(kind, p.value) }}</td>
              <td class="font-mono">#{{ p.solutionId }}</td>
              <td class="table-num">{{ fmtNumber(p.cost / 10000, 2) }}</td>
              <td class="table-num">{{ fmtNumber(p.emission / 1000, 2) }}</td>
              <td class="table-num">{{ fmtNumber(p.duration, 1) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>
  </section>
</template>
