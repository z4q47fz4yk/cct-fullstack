<script setup lang="ts">
/**
 * 决策工具 · 横向条形构成图
 *
 * 名称在左、数值标在条形右端，避免长名称饼图的图例滚动；
 * 超过 maxItems 的条目合并为「其他」。颜色可由调用方按语义指定。
 */
import { computed } from 'vue'
import VChart from 'vue-echarts'
import { use } from 'echarts/core'
import { BarChart } from 'echarts/charts'
import { GridComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import { fmtNumber } from '@/utils/format'
import { getSliceColor, getThemeColors, withOpacity } from '@/utils/themeColors'

use([BarChart, GridComponent, TooltipComponent, CanvasRenderer])

interface BarItem {
  name: string
  value: number
  color?: string
}

const props = withDefaults(
  defineProps<{
    items: BarItem[]
    format: 'tons' | 'wan' | 'number' | 'days'
    maxItems?: number
    height?: number
    /** 名称列宽度（px），名称较长时调大 */
    labelWidth?: number
    /** 合并「其他」时使用灰色；不指定时按调色板取色 */
    othersColor?: string
  }>(),
  { maxItems: 10, height: 240, labelWidth: 112 },
)

const C = computed(() => getThemeColors())

function formatValue(v: number): string {
  if (props.format === 'tons') return `${fmtNumber(v / 1000, 2)} t`
  if (props.format === 'wan') return `${fmtNumber(v / 10000, 2)} 万元`
  if (props.format === 'days') return `${fmtNumber(v, 1)} 天`
  return fmtNumber(v, 2)
}

const rows = computed(() => {
  const sorted = props.items
    .filter((i) => Number.isFinite(i.value) && i.value > 0)
    .sort((a, b) => b.value - a.value)
  const concrete = (color: string) => withOpacity(color, 1)
  if (sorted.length <= props.maxItems) {
    return sorted.map((row, i) => ({ ...row, color: concrete(row.color ?? getSliceColor(i)) }))
  }
  const keep = sorted.slice(0, Math.max(1, props.maxItems - 1))
  const rest = sorted.slice(Math.max(1, props.maxItems - 1))
  const value = rest.reduce((sum, r) => sum + r.value, 0)
  return [
    ...keep.map((row, i) => ({ ...row, color: concrete(row.color ?? getSliceColor(i)) })),
    { name: '其他', value, color: concrete(props.othersColor ?? getThemeColors().label) },
  ]
})

const option = computed(() => {
  const colors = C.value
  const ordered = [...rows.value].reverse()
  return {
    backgroundColor: 'transparent',
    grid: {
      left: props.labelWidth,
      right: 58,
      top: 4,
      bottom: 4,
      containLabel: false,
    },
    tooltip: {
      trigger: 'item' as const,
      backgroundColor: withOpacity(colors.surfaceDeep, 0.95),
      borderColor: withOpacity(colors.primary, 0.3),
      textStyle: { color: colors.baseContent },
      formatter: (p: { name: string; value: number }) =>
        `${p.name}<br/>${formatValue(p.value)}`,
    },
    xAxis: { type: 'value' as const, show: false },
    yAxis: {
      type: 'category' as const,
      data: ordered.map((r) => r.name),
      axisLabel: {
        color: withOpacity(colors.baseContent, 0.72),
        fontSize: 10,
        width: props.labelWidth - 8,
        overflow: 'truncate',
        margin: 6,
      },
      axisLine: { show: false },
      axisTick: { show: false },
    },
    series: [
      {
        type: 'bar' as const,
        barMaxWidth: 14,
        data: ordered.map((r) => ({
          value: r.value,
          itemStyle: { color: r.color, borderRadius: [0, 3, 3, 0] },
          emphasis: {
            itemStyle: { color: r.color, borderRadius: [0, 3, 3, 0] },
          },
        })),
        label: {
          show: true,
          position: 'right' as const,
          color: withOpacity(colors.baseContent, 0.7),
          fontSize: 10,
          formatter: (p: { value: number }) => formatValue(p.value),
        },
      },
    ],
  }
})
</script>

<template>
  <div
    v-if="rows.length > 0"
    class="w-full"
    :style="{ height: `${height}px` }"
  >
    <VChart :option="option" autoresize class="w-full h-full" />
  </div>
  <div v-else class="h-40 flex items-center justify-center text-xs text-fg-subtle">
    暂无数据
  </div>
</template>
