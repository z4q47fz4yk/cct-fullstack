<script setup lang="ts">
/**
 * 决策工具 · 进度管理展示看板
 *
 * 12 栅格组织：工期 KPI → 月度累计曲线 + 楼栋横向工期对比 → 逐工序对照表。
 * 楼栋对比用横向条形图，避免 11 个楼栋名称旋转后难以阅读。
 */
import { computed, ref } from 'vue'
import VChart from 'vue-echarts'
import { use } from 'echarts/core'
import { BarChart, LineChart } from 'echarts/charts'
import { GridComponent, LegendComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import PageHead from '@/components/common/PageHead.vue'
import StatCard from '@/components/common/StatCard.vue'
import ChartEmptyState from '@/components/common/ChartEmptyState.vue'
import DecisionProjectInfo from '@/components/decision/DecisionProjectInfo.vue'
import { useDecisionProgressCompare } from '@/composables/useDecisionApi'
import { fmtNumber } from '@/utils/format'
import { getThemeColors, withOpacity } from '@/utils/themeColors'
import type { DecisionProgressTaskRow } from '@/client/types.gen'

use([BarChart, LineChart, GridComponent, TooltipComponent, LegendComponent, CanvasRenderer])

definePage({
  meta: {
    title: '进度管理展示看板',
    icon: 'timeline',
    showInNav: true,
    parentName: '/project/[projectId]/decision',
    navOrder: 2,
  },
})

const { data, isLoading, error } = useDecisionProgressCompare()

const tasks = computed<DecisionProgressTaskRow[]>(() => data.value?.tasks ?? [])
const months = computed(() => data.value?.months ?? [])

function fmtDateOfDay(day: number | null | undefined): string {
  if (day == null || !data.value?.anchorDate) return '—'
  const parts = data.value.anchorDate.split('-')
  const y = Number(parts[0] ?? 1970)
  const m = Number(parts[1] ?? 1)
  const d = Number(parts[2] ?? 1)
  const base = Date.UTC(y, m - 1, d) + Math.round(day) * 86_400_000
  return new Date(base).toISOString().slice(0, 10)
}

function durationOf(start: number | null | undefined, end: number | null | undefined): number | null {
  if (start == null || end == null) return null
  return Math.max(0, end - start)
}

// ─── 月度累计进度曲线 ─────────────────────────────────────
const progressOption = computed(() => {
  const C = getThemeColors()
  const rows = months.value
  if (rows.length === 0) return {}
  const hasOptimized = rows.some((r) => r.optimizedProgress != null)
  const hasActual = rows.some((r) => r.actualProgress > 0.01)
  const series = [
    {
      name: '计划进度',
      type: 'line' as const,
      smooth: true,
      symbolSize: 4,
      lineStyle: { width: 2, color: C.blue, type: 'dashed' as const },
      itemStyle: { color: C.blue },
      emphasis: {
        lineStyle: { width: 2, color: C.blue, type: 'dashed' as const },
        itemStyle: { color: C.blue },
      },
      data: rows.map((r) => Math.round(r.planProgress * 10) / 10),
    },
    ...(hasOptimized
      ? [
          {
            name: '优化进度',
            type: 'line' as const,
            smooth: true,
            symbolSize: 4,
            lineStyle: { width: 2, color: C.violet },
            itemStyle: { color: C.violet },
            emphasis: {
              lineStyle: { width: 2, color: C.violet },
              itemStyle: { color: C.violet },
            },
            data: rows.map((r) => Math.round((r.optimizedProgress ?? 0) * 10) / 10),
          },
        ]
      : []),
    ...(hasActual
      ? [
          {
            name: '实际进度',
            type: 'line' as const,
            smooth: true,
            symbolSize: 4,
            lineStyle: { width: 2.5, color: C.success },
            itemStyle: { color: C.success },
            emphasis: {
              lineStyle: { width: 2.5, color: C.success },
              itemStyle: { color: C.success },
            },
            data: rows.map((r) => Math.round(r.actualProgress * 10) / 10),
          },
        ]
      : []),
  ]
  return {
    backgroundColor: 'transparent',
    grid: { left: 48, right: 20, top: 36, bottom: 30 },
    tooltip: {
      trigger: 'axis' as const,
      backgroundColor: withOpacity(C.surfaceDeep, 0.95),
      borderColor: withOpacity(C.primary, 0.3),
      textStyle: { color: C.baseContent },
      valueFormatter: (v: number) => `${fmtNumber(v, 1)}%`,
    },
    legend: { top: 0, itemWidth: 10, itemHeight: 8, textStyle: { color: withOpacity(C.baseContent, 0.75), fontSize: 11 } },
    xAxis: {
      type: 'category' as const,
      data: rows.map((r) => r.month),
      axisLabel: { color: withOpacity(C.baseContent, 0.65), fontSize: 10 },
      axisLine: { lineStyle: { color: withOpacity(C.label, 0.3) } },
    },
    yAxis: {
      type: 'value' as const,
      name: '累计进度（%）',
      min: 0,
      max: 100,
      nameTextStyle: { color: withOpacity(C.baseContent, 0.55), fontSize: 10 },
      axisLabel: { color: withOpacity(C.baseContent, 0.65), fontSize: 10 },
      splitLine: { lineStyle: { color: withOpacity(C.label, 0.12) } },
    },
    series,
  }
})

// ─── 楼栋维度工期对比（横向） ─────────────────────────────
const buildings = computed(() => Array.from(new Set(tasks.value.map((t) => t.building))))
const buildingFilter = ref<string>('全部')

const buildingStats = computed(() => {
  const map = new Map<
    string,
    {
      planStart: number | null
      planEnd: number | null
      optStart: number | null
      optEnd: number | null
      actStart: number | null
      actEnd: number | null
    }
  >()
  for (const t of tasks.value) {
    const cur =
      map.get(t.building) ??
      { planStart: null, planEnd: null, optStart: null, optEnd: null, actStart: null, actEnd: null }
    const update = (
      key: 'planStart' | 'planEnd' | 'optStart' | 'optEnd' | 'actStart' | 'actEnd',
      v: number | null | undefined,
    ) => {
      if (v == null) return
      const prev = cur[key]
      cur[key] = prev == null ? v : key.endsWith('Start') ? Math.min(prev, v) : Math.max(prev, v)
    }
    update('planStart', t.planStartDay)
    update('planEnd', t.planEndDay)
    update('optStart', t.optStartDay)
    update('optEnd', t.optEndDay)
    update('actStart', t.actualStartDay)
    update('actEnd', t.actualEndDay)
    map.set(t.building, cur)
  }
  return Array.from(map.entries()).map(([name, v]) => ({
    name,
    planDays: durationOf(v.planStart, v.planEnd),
    optDays: durationOf(v.optStart, v.optEnd),
    actualDays: durationOf(v.actStart, v.actEnd),
  }))
})

const buildingOption = computed(() => {
  const C = getThemeColors()
  const rows = buildingStats.value
  if (rows.length === 0) return {}
  const hasOpt = rows.some((r) => r.optDays != null)
  const hasActual = rows.some((r) => r.actualDays != null)
  const seriesSpec = [
    { name: '计划工期', key: 'planDays' as const, color: C.blue },
    ...(hasOpt ? [{ name: '优化工期', key: 'optDays' as const, color: C.violet }] : []),
    ...(hasActual ? [{ name: '实际工期', key: 'actualDays' as const, color: C.success }] : []),
  ]
  return {
    backgroundColor: 'transparent',
    grid: { left: 88, right: 24, top: 34, bottom: 26 },
    tooltip: {
      trigger: 'axis' as const,
      axisPointer: { type: 'shadow' as const },
      backgroundColor: withOpacity(C.surfaceDeep, 0.95),
      borderColor: withOpacity(C.primary, 0.3),
      textStyle: { color: C.baseContent },
      valueFormatter: (v: number | null) => (v == null ? '—' : `${fmtNumber(v, 1)} 天`),
    },
    legend: { top: 0, itemWidth: 10, itemHeight: 8, textStyle: { color: withOpacity(C.baseContent, 0.75), fontSize: 11 } },
    xAxis: {
      type: 'value' as const,
      name: '天',
      nameTextStyle: { color: withOpacity(C.baseContent, 0.55), fontSize: 10 },
      axisLabel: { color: withOpacity(C.baseContent, 0.65), fontSize: 10 },
      splitLine: { lineStyle: { color: withOpacity(C.label, 0.12) } },
    },
    yAxis: {
      type: 'category' as const,
      inverse: true,
      data: rows.map((r) => r.name),
      axisLabel: {
        color: withOpacity(C.baseContent, 0.72),
        fontSize: 10,
        width: 78,
        overflow: 'truncate',
      },
      axisLine: { lineStyle: { color: withOpacity(C.label, 0.25) } },
      axisTick: { show: false },
    },
    series: seriesSpec.map((s) => ({
      name: s.name,
      type: 'bar' as const,
      barMaxWidth: 8,
      itemStyle: { color: s.color, borderRadius: [0, 3, 3, 0] },
      emphasis: { itemStyle: { color: s.color } },
      data: rows.map((r) => (r[s.key] == null ? null : Math.round(r[s.key]! * 10) / 10)),
    })),
  }
})

// ─── 逐工序对照表 ─────────────────────────────────────────
const categories = computed(() => Array.from(new Set(tasks.value.map((t) => t.category))))
const categoryFilter = ref<string>('全部')

const filteredTasks = computed(() =>
  tasks.value.filter(
    (t) =>
      (buildingFilter.value === '全部' || t.building === buildingFilter.value) &&
      (categoryFilter.value === '全部' || t.category === categoryFilter.value),
  ),
)

const summary = computed(() => {
  const rows = tasks.value
  let minAct: number | null = null
  let maxAct: number | null = null
  for (const r of rows) {
    if (r.actualStartDay != null) minAct = minAct == null ? r.actualStartDay : Math.min(minAct, r.actualStartDay)
    if (r.actualEndDay != null) maxAct = maxAct == null ? r.actualEndDay : Math.max(maxAct, r.actualEndDay)
  }
  const plan = data.value?.planDuration ?? null
  const optimized = data.value?.optimizedDuration ?? null
  return {
    plan,
    optimized,
    actual: minAct != null && maxAct != null ? maxAct - minAct : null,
    saved: plan != null && optimized != null ? plan - optimized : null,
  }
})

function daysOf(t: DecisionProgressTaskRow) {
  return {
    plan: durationOf(t.planStartDay, t.planEndDay),
    opt: durationOf(t.optStartDay, t.optEndDay),
    actual: durationOf(t.actualStartDay, t.actualEndDay),
  }
}
</script>

<template>
  <div class="h-full flex flex-col gap-4 overflow-y-auto">
    <PageHead
      title="进度管理展示看板"
      subtitle="项目基本信息 · 计划进度 / 优化进度 / 实际进度对比（楼栋、工序与月度累计）"
    />

    <DecisionProjectInfo />

    <div class="stat-row">
      <StatCard
        label="计划总工期"
        :value="summary.plan == null ? '—' : fmtNumber(summary.plan, 1)"
        :unit="summary.plan == null ? '' : '天'"
        icon="event"
        color="primary"
        size="sm"
      />
      <StatCard
        label="优化总工期"
        :value="summary.optimized == null ? '—' : fmtNumber(summary.optimized, 1)"
        :unit="summary.optimized == null ? '' : '天'"
        icon="bolt"
        color="info"
        size="sm"
      />
      <StatCard
        label="实际工期（截至当前）"
        :value="summary.actual == null ? '—' : fmtNumber(summary.actual, 1)"
        :unit="summary.actual == null ? '' : '天'"
        icon="timeline"
        color="success"
        size="sm"
      />
      <StatCard
        label="优化压缩工期"
        :value="summary.saved == null ? '—' : fmtNumber(summary.saved, 1)"
        :unit="summary.saved == null ? '' : '天'"
        icon="compress"
        color="warning"
        size="sm"
      />
    </div>

    <div v-if="isLoading && !data" class="skeleton h-64 rounded-lg" />
    <div v-else-if="error && !data" class="panel p-6 text-center text-sm text-error">
      进度数据加载失败
    </div>
    <template v-else>
      <div class="grid grid-cols-12 gap-4 items-stretch">
        <!-- 月度累计进度曲线 -->
        <section class="panel p-4 flex flex-col gap-3 col-span-12 xl:col-span-7">
          <div class="flex items-center justify-between gap-3 flex-wrap">
            <h2 class="section-title !mb-0">月度累计进度对比</h2>
            <span v-if="data?.runId" class="text-[11px] font-mono text-fg-subtle">
              优化方案 #{{ data?.solutionId }} · Run #{{ data.runId.slice(0, 8) }}
            </span>
            <span v-else class="text-[11px] text-fg-subtle">暂无优化运行，仅显示计划 / 实际</span>
          </div>
          <div v-if="months.length > 0" class="h-96">
            <VChart :option="progressOption" autoresize class="w-full h-full" />
          </div>
          <ChartEmptyState v-else icon="timeline" title="暂无进度数据" />
          <p class="text-[11px] text-fg-subtle">
            对比锚点 {{ data?.anchorDate ?? '—' }}；实际进度按各工序进度记录线性插值。
          </p>
        </section>

        <!-- 楼栋维度工期对比 -->
        <section class="panel p-4 flex flex-col gap-3 col-span-12 xl:col-span-5">
          <div class="flex items-center justify-between gap-2">
            <h2 class="section-title !mb-0">楼栋工期对比</h2>
            <span class="text-[11px] text-fg-subtle">计划 / 优化 / 实际（天）</span>
          </div>
          <div v-if="buildingStats.length > 0" class="h-96">
            <VChart :option="buildingOption" autoresize class="w-full h-full" />
          </div>
          <ChartEmptyState v-else icon="apartment" title="暂无楼栋数据" />
        </section>
      </div>

      <!-- 逐工序对照表 -->
      <section class="panel p-4 flex flex-col gap-3">
        <div class="flex items-center justify-between gap-3 flex-wrap">
          <h2 class="section-title !mb-0">逐工序进度对照</h2>
          <div class="flex items-center gap-3 flex-wrap">
            <label class="flex items-center gap-1.5 text-xs text-fg-muted">
              楼栋
              <select v-model="buildingFilter" class="select select-xs select-bordered" aria-label="选择楼栋">
                <option value="全部">全部楼栋</option>
                <option v-for="b in buildings" :key="b" :value="b">{{ b }}</option>
              </select>
            </label>
            <label class="flex items-center gap-1.5 text-xs text-fg-muted">
              工序
              <select v-model="categoryFilter" class="select select-xs select-bordered" aria-label="选择工序">
                <option value="全部">全部工序</option>
                <option v-for="c in categories" :key="c" :value="c">{{ c }}</option>
              </select>
            </label>
          </div>
        </div>
        <div class="overflow-auto max-h-96">
          <table class="table table-sm">
            <thead class="sticky top-0 bg-base-100">
              <tr>
                <th>楼栋</th>
                <th>工序</th>
                <th>计划日期</th>
                <th>优化日期</th>
                <th>实际日期</th>
                <th class="table-num">完成度</th>
                <th>状态</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="t in filteredTasks" :key="`${t.building}-${t.category}`">
                <td class="text-xs text-fg-muted whitespace-nowrap">{{ t.building }}</td>
                <td class="font-medium">
                  {{ t.category }}
                  <span v-if="(t.taskCount ?? 1) > 1" class="text-[11px] text-fg-subtle ml-1">
                    （{{ t.taskCount }} 项任务）
                  </span>
                </td>
                <td class="text-xs whitespace-nowrap">
                  {{ fmtDateOfDay(t.planStartDay) }} ~ {{ fmtDateOfDay(t.planEndDay) }}
                  <span v-if="daysOf(t).plan != null" class="text-[11px] text-fg-subtle ml-1">
                    {{ fmtNumber(daysOf(t).plan!, 0) }} 天
                  </span>
                </td>
                <td class="text-xs whitespace-nowrap">
                  <template v-if="t.optStartDay != null">
                    {{ fmtDateOfDay(t.optStartDay) }} ~ {{ fmtDateOfDay(t.optEndDay) }}
                    <span v-if="daysOf(t).opt != null" class="text-[11px] text-fg-subtle ml-1">
                      {{ fmtNumber(daysOf(t).opt!, 0) }} 天
                    </span>
                  </template>
                  <template v-else>—</template>
                </td>
                <td class="text-xs whitespace-nowrap">
                  <template v-if="t.actualStartDate">
                    {{ t.actualStartDate }} ~ {{ t.actualCompletionDate ?? '进行中' }}
                    <span v-if="daysOf(t).actual != null" class="text-[11px] text-fg-subtle ml-1">
                      {{ fmtNumber(daysOf(t).actual!, 0) }} 天
                    </span>
                  </template>
                  <template v-else>—</template>
                </td>
                <td class="table-num">{{ fmtNumber(t.currentPercent ?? 0, 1) }}%</td>
                <td>
                  <span
                    class="text-xs px-2 py-0.5 rounded-full"
                    :class="t.isCompleted ? 'bg-success/15 text-success' : (t.currentPercent ?? 0) > 0 ? 'bg-info/15 text-info' : 'bg-base-300/60 text-fg-muted'"
                  >
                    {{ t.isCompleted ? '已完成' : (t.currentPercent ?? 0) > 0 ? '进行中' : '未开始' }}
                  </span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <p class="text-[11px] text-fg-subtle">
          计划 / 优化日期按锚点 {{ data?.anchorDate }} 与相对天数换算；实际日期与完成度取自工序进度记录（未完成工序以当前日期为截止）。
        </p>
      </section>
    </template>
  </div>
</template>
