<script setup lang="ts">
/**
 * 甘特图组件（纯展示）
 *
 * 职责：根据 startDay / duration 在时间轴上定位条形。
 * 不关心业务含义（关键路径、完成度等），所有语义信息由调用方通过 label / color / meta / tooltipFormatter 注入。
 * 无外框、宽度自适应；Y 轴标签超宽省略，X 轴刻度自动取整且防重叠。
 * 右上角可进入页内全屏（Esc 退出），全屏时铺满视口并锁定页面滚动。
 */
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useResizeObserver } from '@vueuse/core'
import VChart from 'vue-echarts'
import { use } from 'echarts/core'
import { BarChart } from 'echarts/charts'
import { GridComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import type { DefaultLabelFormatterCallbackParams } from 'echarts'
import { getThemeColors } from '@/utils/themeColors'

use([BarChart, GridComponent, TooltipComponent, CanvasRenderer])

// ──── 类型 ────────────────────────────────────────────────

export interface GanttChartItem<M = unknown> {
  /** Y 轴标签（调用方拼装，组件原样展示） */
  label: string
  /** 条形起始位置（天） */
  startDay: number
  /** 工期（天） */
  duration: number
  /** 条形颜色（调用方决定着色逻辑） */
  color: string
  /** 任意附加数据，透传至 tooltipFormatter */
  meta?: M
}

export interface GanttChartProps<M = unknown> {
  items: GanttChartItem<M>[]
  totalDays: number
  /** 自定义 tooltip 内容；返回 HTML 字符串。不传则隐藏 tooltip。 */
  tooltipFormatter?: (item: GanttChartItem<M>) => string
  /** 条形宽度百分比，默认 60% */
  barWidth?: string
  /** Y 轴标签最大宽度（px），不传则按容器宽度自适应 */
  labelWidth?: number
  /** 容器高度类名，默认 h-80 md:h-96 */
  heightClass?: string
  /** 单屏最多展示的工序行数，超出时启用纵向滚动，默认 10 */
  maxVisibleRows?: number
}

// ──── Props ───────────────────────────────────────────────

const {
  items,
  totalDays,
  tooltipFormatter,
  barWidth = '60%',
  labelWidth,
  heightClass = 'h-80 md:h-96',
  maxVisibleRows = 10,
} = defineProps<GanttChartProps>()

// ──── 自适应标签宽度 ──────────────────────────────────────

const containerEl = ref<HTMLElement | null>(null)
const containerWidth = ref(0)
useResizeObserver(containerEl, (entries) => {
  containerWidth.value = entries[0]?.contentRect.width ?? 0
})

// ──── 页内全屏 ────────────────────────────────────────────

/** 页内全屏：图表铺满视口，Esc 退出；全屏时锁定页面滚动 */
const fullscreen = ref(false)

function toggleFullscreen() {
  fullscreen.value = !fullscreen.value
}

function handleKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape' && fullscreen.value) {
    fullscreen.value = false
  }
}

watch(fullscreen, (on) => {
  document.body.style.overflow = on ? 'hidden' : ''
})

onMounted(() => {
  window.addEventListener('keydown', handleKeydown)
})

onBeforeUnmount(() => {
  window.removeEventListener('keydown', handleKeydown)
  document.body.style.overflow = ''
})

const effectiveLabelWidth = computed(() => {
  if (labelWidth && labelWidth > 0) return labelWidth
  if (containerWidth.value <= 0) return 160
  return Math.min(200, Math.max(96, Math.round(containerWidth.value * 0.22)))
})

// ──── X 轴刻度（按绘图区像素宽度自适应，目标约 52px/刻度） ────

const xAxisInterval = computed(() => {
  const days = Math.max(1, totalDays)
  const plotWidth =
    containerWidth.value > 0
      ? Math.max(200, containerWidth.value - effectiveLabelWidth.value - 40)
      : 900
  const maxTicks = Math.max(6, Math.floor(plotWidth / 52))
  const rawStep = days / maxTicks
  const mag = 10 ** Math.floor(Math.log10(rawStep))
  const norm = rawStep / mag
  const nice = norm <= 1 ? 1 : norm <= 2 ? 2 : norm <= 2.5 ? 2.5 : norm <= 5 ? 5 : 10
  return nice * mag
})

interface GanttBarData {
  value: number
  itemStyle: { color: string }
  item: GanttChartItem
}

const chartOption = computed(() => {
  const categoryData = items.map((i) => i.label)
  const offsetData = items.map((i) => i.startDay)
  const barData = items.map((i) => ({
    value: i.duration,
    itemStyle: { color: i.color },
    item: i,
  }))
  const themeColors = getThemeColors()
  const needScroll = items.length > maxVisibleRows
  const endPct = Math.min(100, (maxVisibleRows / Math.max(1, items.length)) * 100)
  const spanPct = (maxVisibleRows / Math.max(1, items.length)) * 100
  return {
    tooltip: {
      trigger: 'item' as const,
      confine: true,
      formatter: (params: DefaultLabelFormatterCallbackParams) => {
        if (params.seriesIndex === 0) return ''
        const item = (params.data as GanttBarData).item
        if (!item || !tooltipFormatter) return ''
        return tooltipFormatter(item)
      },
    },
    dataZoom: needScroll
      ? [
          {
            type: 'slider' as const,
            yAxisIndex: 0,
            right: 4,
            top: 16,
            bottom: 36,
            width: 10,
            start: 0,
            end: endPct,
            minSpan: spanPct,
            maxSpan: spanPct,
            borderColor: 'transparent',
            backgroundColor: 'color-mix(in oklch, var(--color-base-content) 6%, transparent)',
            fillerColor: 'color-mix(in oklch, var(--color-primary) 25%, transparent)',
            handleStyle: { color: themeColors.primary, borderColor: 'transparent' },
            moveHandleStyle: { color: themeColors.primary },
            showDetail: false,
          },
          {
            type: 'inside' as const,
            yAxisIndex: 0,
            start: 0,
            end: endPct,
            minSpan: spanPct,
            maxSpan: spanPct,
            zoomOnMouseWheel: false,
            moveOnMouseWheel: true,
          },
        ]
      : [],
    grid: {
      left: 8,
      right: needScroll ? 30 : 24,
      top: 16,
      bottom: 32,
      containLabel: true,
    },
    xAxis: {
      type: 'value' as const,
      min: 0,
      max: Math.max(1, totalDays),
      interval: xAxisInterval.value,
      name: '天',
      nameTextStyle: { color: themeColors.label, fontSize: 11 },
      axisLabel: {
        color: themeColors.label,
        fontSize: 11,
        hideOverlap: true,
        formatter: (v: number) => `${v}`,
      },
      axisLine: { lineStyle: { color: themeColors.axis } },
      axisTick: { lineStyle: { color: themeColors.axis } },
      splitLine: { lineStyle: { color: themeColors.splitLine } },
    },
    yAxis: {
      type: 'category' as const,
      data: categoryData,
      inverse: true,
      axisLine: { lineStyle: { color: themeColors.axis } },
      axisTick: { show: false },
      axisLabel: {
        color: themeColors.label,
        fontSize: 12,
        width: Math.max(72, effectiveLabelWidth.value - 16),
        overflow: 'truncate' as const,
      },
    },
    series: [
      {
        name: 'offset',
        type: 'bar' as const,
        stack: 'gantt',
        data: offsetData,
        barWidth,
        itemStyle: { color: 'transparent', borderColor: 'transparent' },
        silent: true,
        tooltip: { show: false },
      },
      {
        name: 'duration',
        type: 'bar' as const,
        stack: 'gantt',
        data: barData,
        barWidth,
        itemStyle: { borderRadius: 4 },
        emphasis: { disabled: true },
      },
    ],
  }
})
</script>

<template>
  <div
    ref="containerEl"
    class="gantt-chart w-full"
    :class="[heightClass, { 'gantt-chart--fullscreen bg-base-100': fullscreen }]"
  >
    <button
      type="button"
      class="gantt-chart__fullscreen"
      :aria-label="fullscreen ? '退出全屏' : '全屏查看甘特图'"
      :title="fullscreen ? '退出全屏（Esc）' : '全屏查看甘特图'"
      @click="toggleFullscreen"
    >
      <span class="material-symbols-outlined icon-sm">
        {{ fullscreen ? 'close_fullscreen' : 'open_in_full' }}
      </span>
    </button>
    <v-chart :option="chartOption" :autoresize="true" class="w-full h-full" />
  </div>
</template>

<style scoped>
.gantt-chart {
  position: relative;
}

/* 定位在右侧缩放条（dataZoom，right: 4px、宽 10px）之外，避免遮挡 */
.gantt-chart__fullscreen {
  position: absolute;
  top: 2px;
  right: 24px;
  z-index: 2;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 1.75rem;
  height: 1.75rem;
  border-radius: 0.375rem;
  color: inherit;
  opacity: 0.5;
  transition:
    opacity 0.15s ease,
    background-color 0.15s ease;
}

.gantt-chart__fullscreen:hover,
.gantt-chart__fullscreen:focus-visible {
  opacity: 1;
  background: color-mix(in oklch, currentColor 12%, transparent);
}

.gantt-chart--fullscreen {
  position: fixed;
  inset: 0;
  z-index: 60;
  padding: 1rem;
  height: 100vh !important;
}
</style>
