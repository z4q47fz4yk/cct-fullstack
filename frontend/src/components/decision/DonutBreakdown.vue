<script setup lang="ts">
/**
 * 决策工具 · 环形构成图（自定义图例）
 *
 * 用自定义图例替代 ECharts 滚动图例：名称、数值、占比一次展示，
 * 超过 maxItems 的切片合并为「其他」，适合高密度看板。
 */
import { computed } from 'vue'
import VChart from 'vue-echarts'
import { use } from 'echarts/core'
import { PieChart } from 'echarts/charts'
import { TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import { fmtNumber } from '@/utils/format'
import { getSliceColor, getThemeColors, withOpacity } from '@/utils/themeColors'

use([PieChart, TooltipComponent, CanvasRenderer])

export type BreakdownFormat = 'tons' | 'wan' | 'percent' | 'number'

interface BreakdownItem {
  name: string
  value: number
  color?: string
}

const props = withDefaults(
  defineProps<{
    items: BreakdownItem[]
    /** 数值口径：tons=kg→t，wan=元→万元，percent=百分比，number=原值 */
    format: BreakdownFormat
    /** 原始总量（用于占比分母），缺省按全部正值切片求和 */
    total?: number
    maxItems?: number
    size?: 'sm' | 'md'
    digits?: number
    /** 图例是否显示占比 */
    showShare?: boolean
    /** 图例方向：horizontal=环形图在左图例在右；vertical=环形图在上图例在下 */
    orientation?: 'horizontal' | 'vertical'
  }>(),
  { maxItems: 8, size: 'md', digits: 2, showShare: true, orientation: 'horizontal' },
)

const C = computed(() => getThemeColors())

function formatValue(v: number): string {
  if (props.format === 'tons') return `${fmtNumber(v / 1000, props.digits)} t`
  if (props.format === 'wan') return `${fmtNumber(v / 10000, props.digits)} 万元`
  if (props.format === 'percent') return `${fmtNumber(v, props.digits)}%`
  return fmtNumber(v, props.digits)
}

const positive = computed(() =>
  props.items
    .filter((i) => Number.isFinite(i.value) && i.value > 0)
    .sort((a, b) => b.value - a.value),
)

const totalValue = computed(
  () => props.total ?? positive.value.reduce((sum, i) => sum + i.value, 0),
)

const displayed = computed(() => {
  const rows = positive.value
  const concrete = (color: string) => withOpacity(color, 1)
  if (rows.length <= props.maxItems) {
    return rows.map((row, i) => ({ ...row, color: concrete(row.color ?? getSliceColor(i)) }))
  }
  const keep = rows.slice(0, Math.max(1, props.maxItems - 1))
  const rest = rows.slice(Math.max(1, props.maxItems - 1))
  const value = rest.reduce((sum, r) => sum + r.value, 0)
  return [
    ...keep.map((row, i) => ({ ...row, color: concrete(row.color ?? getSliceColor(i)) })),
    { name: '其他', value, color: concrete(getThemeColors().label) },
  ]
})

const option = computed(() => {
  const colors = C.value
  const rows = displayed.value
  const small = props.size === 'sm'
  return {
    backgroundColor: 'transparent',
    tooltip: {
      trigger: 'item' as const,
      backgroundColor: withOpacity(colors.surfaceDeep, 0.95),
      borderColor: withOpacity(colors.primary, 0.3),
      textStyle: { color: colors.baseContent },
      formatter: (p: { name: string; value: number; percent: number }) =>
        `${p.name}<br/>${formatValue(p.value)} · ${fmtNumber(p.percent, 1)}%`,
    },
    series: [
      {
        type: 'pie' as const,
        radius: small ? ['46%', '70%'] : ['52%', '74%'],
        center: ['50%', '50%'],
        avoidLabelOverlap: true,
        label: { show: false },
        labelLine: { show: false },
        emphasis: { scaleSize: 4 },
        data: rows.map((d) => ({
          name: d.name,
          value: d.value,
          itemStyle: { color: d.color },
          // 显式指定悬停颜色：主题灰等颜色可能来自 oklch，ECharts 自动 lift 会产生无效颜色
          emphasis: { itemStyle: { color: d.color } },
        })),
      },
    ],
  }
})
</script>

<template>
  <div
    class="flex min-w-0"
    :class="
      orientation === 'vertical'
        ? 'flex-col items-stretch gap-2'
        : ['items-center', size === 'sm' ? 'gap-2' : 'gap-3']
    "
  >
    <div
      class="shrink-0"
      :class="
        orientation === 'vertical'
          ? ['mx-auto', size === 'sm' ? 'w-20 h-20' : 'w-28 h-28']
          : [size === 'sm' ? 'w-24 h-24' : 'w-32 h-32']
      "
    >
      <VChart v-if="displayed.length > 0" :option="option" autoresize class="w-full h-full" />
      <div
        v-else
        class="w-full h-full flex items-center justify-center text-[11px] text-fg-subtle"
      >
        暂无数据
      </div>
    </div>
    <ul class="min-w-0 flex-1 space-y-1">
      <li
        v-for="row in displayed"
        :key="row.name"
        class="flex items-center gap-1.5 text-[11px] leading-4"
      >
        <span
          class="w-2 h-2 rounded-full shrink-0"
          :style="{ backgroundColor: row.color }"
        />
        <span class="min-w-0 flex-1 truncate text-fg-muted" :title="row.name">
          {{ row.name }}
        </span>
        <span class="font-num text-base-content whitespace-nowrap">
          {{ formatValue(row.value) }}
        </span>
        <span
          v-if="showShare && totalValue > 0"
          class="font-num text-fg-subtle whitespace-nowrap w-10 text-right"
        >
          {{ fmtNumber((row.value / totalValue) * 100, 1) }}%
        </span>
      </li>
    </ul>
  </div>
</template>
