<script setup lang="ts">
/**
 * ProgressTimelinePlot - 施工进度 Plotly 主图（三区：甘特 / 碳排柱 / 天气）
 *
 * 纯渲染壳：业务数据在页面层组装为 ProgressPlotData 传入，本组件负责
 * 动态加载 plotly.js 并管理容器实例（newPlot 首渲 / react 增量更新 / purge）。
 * 右上角可进入页内全屏，全屏后图表高度跟随视口。
 */
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { loadPlotly, type PlotlyApi } from '@/utils/plotly'
import { buildProgressPlotFigure, type ProgressPlotData } from '@/composables/useProgressPlotFigure'

const props = defineProps<{
  data: ProgressPlotData
  /** 图表高度（px） */
  height?: number
}>()

const el = ref<HTMLDivElement | null>(null)
const fullscreen = ref(false)
let plotly: PlotlyApi | null = null
let rendered = false

async function render() {
  if (!el.value) return
  if (!plotly) plotly = await loadPlotly()
  const fig = buildProgressPlotFigure(props.data)
  // 窄类型对象即 plotly 运行时接受的普通 figure；此处按包 API 形态断言
  const p = plotly as unknown as {
    newPlot: (e: HTMLElement, d: unknown, l: unknown, c?: unknown) => Promise<unknown>
    react: (e: HTMLElement, d: unknown, l: unknown, c?: unknown) => Promise<unknown>
    Plots?: { resize: (e: HTMLElement) => void }
  }
  if (rendered) {
    await p.react(el.value, fig.data, fig.layout, { responsive: true, displayModeBar: false })
  } else {
    await p.newPlot(el.value, fig.data, fig.layout, { responsive: true, displayModeBar: false })
    rendered = true
  }
}

function resizePlot() {
  const p = plotly as unknown as { Plots?: { resize: (e: HTMLElement) => void } } | null
  if (p?.Plots && el.value) p.Plots.resize(el.value)
}

function toggleFullscreen() {
  fullscreen.value = !fullscreen.value
}

function handleKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape' && fullscreen.value) fullscreen.value = false
}

watch(fullscreen, (on) => {
  document.body.style.overflow = on ? 'hidden' : ''
  void nextTick(() => resizePlot())
})

watch(
  () => props.data,
  () => {
    void render()
  },
  { deep: true },
)

onMounted(() => {
  void render()
  window.addEventListener('keydown', handleKeydown)
})

onBeforeUnmount(() => {
  window.removeEventListener('keydown', handleKeydown)
  document.body.style.overflow = ''
  if (plotly && el.value) {
    const p = plotly as unknown as { purge: (e: HTMLElement) => void }
    p.purge(el.value)
  }
  rendered = false
})
</script>

<template>
  <div
    class="progress-plot w-full"
    :class="{ 'progress-plot--fullscreen bg-base-100': fullscreen }"
    :style="{ height: fullscreen ? '100%' : `${height ?? 480}px` }"
  >
    <button
      type="button"
      class="progress-plot__fullscreen"
      :aria-label="fullscreen ? '退出全屏' : '全屏查看图表'"
      :title="fullscreen ? '退出全屏（Esc）' : '全屏查看图表'"
      @click="toggleFullscreen"
    >
      <span class="material-symbols-outlined icon-sm">
        {{ fullscreen ? 'close_fullscreen' : 'open_in_full' }}
      </span>
    </button>
    <div ref="el" class="w-full h-full" />
  </div>
</template>

<style scoped>
.progress-plot {
  position: relative;
}

.progress-plot__fullscreen {
  position: absolute;
  top: 0;
  right: 0;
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

.progress-plot__fullscreen:hover,
.progress-plot__fullscreen:focus-visible {
  opacity: 1;
  background: color-mix(in oklch, currentColor 12%, transparent);
}

.progress-plot--fullscreen {
  position: fixed;
  inset: 0;
  z-index: 60;
  padding: 1rem;
  height: 100vh !important;
}
</style>
