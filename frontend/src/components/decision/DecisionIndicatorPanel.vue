<script setup lang="ts">
/**
 * 决策工具 · 项目综合指标及项目横向对比
 *
 * 四项指标：总碳排放量、单位建筑面积碳排放强度、单位人员碳排放强度
 * （按人工工日）、单位成本碳排放强度（按成本万元）。
 * 可选传入 runId/solutionId：当前项目采用优化解口径（用于优化结果看板）。
 */
import { computed } from 'vue'
import VChart from 'vue-echarts'
import { use } from 'echarts/core'
import { RadarChart } from 'echarts/charts'
import { LegendComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import StatCard from '@/components/common/StatCard.vue'
import ChartEmptyState from '@/components/common/ChartEmptyState.vue'
import {
  useDecisionIndicators,
  type DecisionScope,
} from '@/composables/useDecisionApi'
import { fmtNumber } from '@/utils/format'
import { getSliceColor, getThemeColors, withOpacity } from '@/utils/themeColors'
import type { DecisionIndicatorRow } from '@/client/types.gen'

use([RadarChart, TooltipComponent, LegendComponent, CanvasRenderer])

const props = defineProps<{
  scope: DecisionScope
  runId?: string | null
  solutionId?: number | null
  title?: string
}>()

const { items, isLoading, error } = useDecisionIndicators(
  () => props.scope,
  { runId: () => props.runId ?? null, solutionId: () => props.solutionId ?? null },
)

const current = computed<DecisionIndicatorRow | null>(
  () => items.value.find((i) => i.isCurrent) ?? null,
)

const METRICS = [
  { key: 'totalEmission', label: '总碳排放量', unit: 'tCO₂e', fmt: (v: number) => fmtNumber(v / 1000, 2) },
  { key: 'emissionPerArea', label: '单位建筑面积碳排放强度', unit: 'kgCO₂e/m²', fmt: (v: number) => fmtNumber(v, 1) },
  { key: 'emissionPerLabor', label: '单位人员碳排放强度', unit: 'kgCO₂e/工日', fmt: (v: number) => fmtNumber(v, 2) },
  { key: 'emissionPerCost', label: '单位成本碳排放强度', unit: 'kgCO₂e/万元', fmt: (v: number) => fmtNumber(v, 1) },
] as const

type MetricKey = (typeof METRICS)[number]['key']

function metricValue(row: DecisionIndicatorRow, key: MetricKey): number | null {
  if (key === 'totalEmission') return row.totalEmission / 1000
  const v = row[key]
  return v ?? null
}

const sortedItems = computed(() => {
  const rows = [...items.value]
  const currentRows = rows.filter((r) => r.isCurrent)
  const others = rows
    .filter((r) => !r.isCurrent)
    .sort((a, b) => b.totalEmission - a.totalEmission)
  return [...currentRows, ...others]
})

const RADAR_LABEL: Record<MetricKey, string> = {
  totalEmission: '总排放',
  emissionPerArea: '单位面积',
  emissionPerLabor: '单位人员',
  emissionPerCost: '单位成本',
}

const radarOption = computed(() => {
  const rows = sortedItems.value
  if (rows.length === 0) return {}
  const maxOf = (key: MetricKey) => {
    const vals = rows
      .map((r) => metricValue(r, key))
      .filter((v): v is number => v !== null && Number.isFinite(v))
    return Math.max(1, ...vals) * 1.2
  }
  return {
    backgroundColor: 'transparent',
    tooltip: {
      trigger: 'item',
      formatter: (p: { name: string; dataIndex: number }) => {
        const row = rows[p.dataIndex]
        if (!row) return p.name
        const lines = METRICS.map((m) => {
          const v = metricValue(row, m.key)
          return `${m.label}：${v === null ? '—' : `${m.fmt(v)} ${m.unit}`}`
        })
        return [`<b>${row.name}${row.optimized ? '（优化后）' : ''}</b>`, ...lines].join('<br/>')
      },
    },
    legend: {
      orient: 'vertical',
      right: 0,
      top: 'middle',
      itemWidth: 10,
      itemHeight: 8,
      itemGap: 6,
      textStyle: { fontSize: 11 },
      formatter: (name: string) => (name.length > 12 ? `${name.slice(0, 11)}…` : name),
    },
    radar: {
      radius: '66%',
      center: ['42%', '52%'],
      indicator: METRICS.map((m) => ({ name: RADAR_LABEL[m.key], max: maxOf(m.key) })),
      splitNumber: 4,
      axisName: { fontSize: 11, color: getThemeColors().baseContent },
      splitLine: { lineStyle: { opacity: 0.25 } },
      axisLine: { lineStyle: { opacity: 0.25 } },
    },
    series: [
      {
        type: 'radar' as const,
        symbolSize: 4,
        data: rows.map((row, idx) => {
          const color = withOpacity(getSliceColor(idx), 1)
          return {
            name: row.name,
            value: METRICS.map((m) => metricValue(row, m.key) ?? 0),
            lineStyle: {
              color,
              width: row.isCurrent ? 2.5 : 1.2,
              type: row.isCurrent ? ('solid' as const) : ('dashed' as const),
            },
            itemStyle: { color },
            areaStyle: { color: withOpacity(color, row.isCurrent ? 0.22 : 0.05) },
            emphasis: {
              lineStyle: {
                color,
                width: row.isCurrent ? 2.5 : 1.2,
                type: row.isCurrent ? ('solid' as const) : ('dashed' as const),
              },
              itemStyle: { color },
              areaStyle: { color: withOpacity(color, row.isCurrent ? 0.22 : 0.05) },
            },
          }
        }),
      },
    ],
  }
})
</script>

<template>
  <section class="panel p-4 space-y-4">
    <div class="flex items-center justify-between gap-3 flex-wrap">
      <h2 class="section-title">{{ title ?? '项目综合指标及项目横向对比' }}</h2>
      <span class="text-[11px] text-fg-subtle">
        口径：{{
          props.scope === 'ALL'
            ? '全部（实际 + 计划）'
            : props.scope === 'ACTUAL'
              ? '实际'
              : '计划'
        }} · 单位人员强度按人工工日
      </span>
    </div>

    <div v-if="isLoading && items.length === 0" class="grid grid-cols-2 lg:grid-cols-4 gap-3">
      <div v-for="i in 4" :key="i" class="skeleton h-20 rounded-lg" />
    </div>
    <div v-else-if="error && items.length === 0" class="py-6 text-center text-sm text-error">
      指标加载失败
    </div>
    <template v-else>
      <div v-if="current" class="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <StatCard
          label="总碳排放量"
          :value="fmtNumber(current.totalEmission / 1000, 2)"
          unit="tCO₂e"
          icon="eco"
          color="success"
          :size="'sm'"
        />
        <StatCard
          label="单位建筑面积碳排放强度"
          :value="current.emissionPerArea == null ? '—' : fmtNumber(current.emissionPerArea, 1)"
          :unit="current.emissionPerArea == null ? '' : 'kgCO₂e/m²'"
          icon="domain"
          color="primary"
          :size="'sm'"
        />
        <StatCard
          label="单位人员碳排放强度"
          :value="current.emissionPerLabor == null ? '—' : fmtNumber(current.emissionPerLabor, 2)"
          :unit="current.emissionPerLabor == null ? '' : 'kgCO₂e/工日'"
          icon="engineering"
          color="info"
          :size="'sm'"
        />
        <StatCard
          label="单位成本碳排放强度"
          :value="current.emissionPerCost == null ? '—' : fmtNumber(current.emissionPerCost, 1)"
          :unit="current.emissionPerCost == null ? '' : 'kgCO₂e/万元'"
          icon="payments"
          color="warning"
          :size="'sm'"
        />
      </div>

      <div v-if="items.length > 0" class="grid grid-cols-1 xl:grid-cols-12 gap-4 items-stretch">
        <div class="xl:col-span-5 h-80">
          <VChart :option="radarOption" autoresize class="w-full h-full" />
        </div>
        <div class="xl:col-span-7 overflow-x-auto max-h-80">
          <table class="table table-sm">
            <thead class="sticky top-0 bg-base-100">
              <tr>
                <th>项目</th>
                <th class="table-num">总碳排放（t）</th>
                <th class="table-num">单位面积（kg/m²）</th>
                <th class="table-num">单位人员（kg/工日）</th>
                <th class="table-num">单位成本（kg/万元）</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="row in sortedItems"
                :key="row.projectId"
                :class="row.isCurrent ? 'bg-primary/5' : ''"
              >
                <td class="font-medium">
                  {{ row.name }}
                  <span
                    v-if="row.isCurrent"
                    class="badge badge-primary badge-sm ml-1"
                  >{{ row.optimized ? '当前·优化后' : '当前' }}</span>
                </td>
                <td class="table-num">{{ fmtNumber(row.totalEmission / 1000, 2) }}</td>
                <td class="table-num">
                  {{ row.emissionPerArea == null ? '—' : fmtNumber(row.emissionPerArea, 1) }}
                </td>
                <td class="table-num">
                  {{ row.emissionPerLabor == null ? '—' : fmtNumber(row.emissionPerLabor, 2) }}
                </td>
                <td class="table-num">
                  {{ row.emissionPerCost == null ? '—' : fmtNumber(row.emissionPerCost, 1) }}
                </td>
              </tr>
            </tbody>
          </table>
          <p v-if="current && current.optimized" class="text-[11px] text-fg-subtle mt-2">
            当前项目采用优化解口径（碳排放 / 成本为帕累托解目标值，现值成本）。
          </p>
        </div>
      </div>
      <ChartEmptyState v-else icon="radar" title="暂无指标数据" description="请先录入资源用量" />
    </template>
  </section>
</template>
