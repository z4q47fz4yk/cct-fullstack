<script setup lang="ts">
/**
 * 决策工具 · 进度管理展示看板
 *
 * 展示：项目基本信息、项目计划进度 / 优化进度 / 实际进度对比
 * （总体月度累计进度曲线 + 楼栋维度工期对比 + 逐工序对照表）。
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

// ─── 月度累计进度曲线 ─────────────────────────────────────
const progressOption = computed(() => {
  const C = getThemeColors()
  const rows = months.value
  if (rows.length === 0) return {}
  const hasOptimized = rows.some((r) => r.optimizedProgress != null)
  const series = [
    {
      name: '计划进度',
      type: 'line' as const,
      smooth: true,
      symbolSize: 5,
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
            symbolSize: 5,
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
    {
      name: '实际进度',
      type: 'line' as const,
      smooth: true,
      symbolSize: 5,
      lineStyle: { width: 2.5, color: C.success },
      itemStyle: { color: C.success },
      emphasis: {
        lineStyle: { width: 2.5, color: C.success },
        itemStyle: { color: C.success },
      },
      data: rows.map((r) => Math.round(r.actualProgress * 10) / 10),
    },
  ]
  return {
    backgroundColor: 'transparent',
    grid: { left: 52, right: 20, top: 36, bottom: 30 },
    tooltip: {
      trigger: 'axis' as const,
      backgroundColor: withOpacity(C.surfaceDeep, 0.95),
      borderColor: withOpacity(C.primary, 0.3),
      textStyle: { color: C.baseContent },
      valueFormatter: (v: number) => `${fmtNumber(v, 1)}%`,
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
      name: '累计进度（%）',
      min: 0,
      max: 100,
      nameTextStyle: { color: withOpacity(C.baseContent, 0.55) },
      axisLabel: { color: withOpacity(C.baseContent, 0.65) },
      splitLine: { lineStyle: { color: withOpacity(C.label, 0.15) } },
    },
    series,
  }
})

// ─── 楼栋维度工期对比 ─────────────────────────────────────
const buildings = computed(() => {
  const set = new Set(tasks.value.map((t) => t.building))
  return Array.from(set)
})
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
      cur[key] =
        prev == null ? v : key.endsWith('Start') ? Math.min(prev, v) : Math.max(prev, v)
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
    planDays: v.planStart != null && v.planEnd != null ? v.planEnd - v.planStart : null,
    optDays: v.optStart != null && v.optEnd != null ? v.optEnd - v.optStart : null,
    actualDays: v.actStart != null && v.actEnd != null ? v.actEnd - v.actStart : null,
  }))
})

const buildingOption = computed(() => {
  const C = getThemeColors()
  const rows = buildingStats.value
  if (rows.length === 0) return {}
  const hasOpt = rows.some((r) => r.optDays != null)
  return {
    backgroundColor: 'transparent',
    grid: { left: 56, right: 20, top: 36, bottom: 54 },
    tooltip: {
      trigger: 'axis' as const,
      axisPointer: { type: 'shadow' as const },
      backgroundColor: withOpacity(C.surfaceDeep, 0.95),
      borderColor: withOpacity(C.primary, 0.3),
      textStyle: { color: C.baseContent },
      valueFormatter: (v: number | null) => (v == null ? '—' : `${fmtNumber(v, 1)} 天`),
    },
    legend: { top: 0, textStyle: { color: withOpacity(C.baseContent, 0.75), fontSize: 11 } },
    xAxis: {
      type: 'category' as const,
      data: rows.map((r) => r.name),
      axisLabel: {
        color: withOpacity(C.baseContent, 0.65),
        fontSize: 10,
        interval: 0,
        rotate: 30,
      },
      axisLine: { lineStyle: { color: withOpacity(C.label, 0.3) } },
    },
    yAxis: {
      type: 'value' as const,
      name: '天',
      nameTextStyle: { color: withOpacity(C.baseContent, 0.55) },
      axisLabel: { color: withOpacity(C.baseContent, 0.65) },
      splitLine: { lineStyle: { color: withOpacity(C.label, 0.15) } },
    },
    series: [
      {
        name: '计划工期',
        type: 'bar' as const,
        barMaxWidth: 18,
        itemStyle: { color: C.blue, borderRadius: [3, 3, 0, 0] },
        data: rows.map((r) => (r.planDays == null ? null : Math.round(r.planDays * 10) / 10)),
      },
      ...(hasOpt
        ? [
            {
              name: '优化工期',
              type: 'bar' as const,
              barMaxWidth: 18,
              itemStyle: { color: C.violet, borderRadius: [3, 3, 0, 0] },
              data: rows.map((r) => (r.optDays == null ? null : Math.round(r.optDays * 10) / 10)),
            },
          ]
        : []),
      {
        name: '实际工期',
        type: 'bar' as const,
        barMaxWidth: 18,
        itemStyle: { color: C.success, borderRadius: [3, 3, 0, 0] },
        data: rows.map((r) => (r.actualDays == null ? null : Math.round(r.actualDays * 10) / 10)),
      },
    ],
  }
})

// ─── 逐工序对照表 ─────────────────────────────────────────
const filteredTasks = computed(() =>
  buildingFilter.value === '全部'
    ? tasks.value
    : tasks.value.filter((t) => t.building === buildingFilter.value),
)

const summary = computed(() => {
  const rows = tasks.value
  let minAct: number | null = null
  let maxAct: number | null = null
  for (const r of rows) {
    if (r.actualStartDay != null) minAct = minAct == null ? r.actualStartDay : Math.min(minAct, r.actualStartDay)
    if (r.actualEndDay != null) maxAct = maxAct == null ? r.actualEndDay : Math.max(maxAct, r.actualEndDay)
  }
  return {
    plan: data.value?.planDuration ?? null,
    optimized: data.value?.optimizedDuration ?? null,
    actual: minAct != null && maxAct != null ? maxAct - minAct : null,
  }
})
</script>

<template>
  <div class="h-full flex flex-col gap-4 overflow-y-auto">
    <PageHead
      title="进度管理展示看板"
      subtitle="项目基本信息 · 计划进度 / 优化进度 / 实际进度对比（楼栋与工序）"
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
        label="实际工期"
        :value="summary.actual == null ? '—' : fmtNumber(summary.actual, 1)"
        :unit="summary.actual == null ? '' : '天'"
        icon="timeline"
        color="success"
        size="sm"
      />
      <StatCard
        label="对比锚点日期"
        :value="data?.anchorDate ?? '—'"
        icon="flag"
        color="neutral"
        size="sm"
      />
    </div>

    <div v-if="isLoading && !data" class="skeleton h-64 rounded-lg" />
    <div v-else-if="error && !data" class="panel p-6 text-center text-sm text-error">
      进度数据加载失败
    </div>
    <template v-else>
      <div class="grid grid-cols-1 xl:grid-cols-2 gap-4 items-start">
        <!-- 月度累计进度曲线 -->
        <section class="panel p-4 flex flex-col gap-3">
          <div class="flex items-center justify-between gap-3 flex-wrap">
            <h2 class="section-title">月度累计进度对比</h2>
            <span v-if="data?.runId" class="text-[11px] font-mono text-fg-subtle">
              优化方案 #{{ data?.solutionId }} · Run #{{ data.runId.slice(0, 8) }}
            </span>
            <span v-else class="text-[11px] text-fg-subtle">暂无优化运行，仅显示计划 / 实际</span>
          </div>
          <div v-if="months.length > 0" class="h-72">
            <VChart :option="progressOption" autoresize class="w-full h-full" />
          </div>
          <ChartEmptyState v-else icon="timeline" title="暂无进度数据" />
        </section>

        <!-- 楼栋维度工期对比 -->
        <section class="panel p-4 flex flex-col gap-3">
          <h2 class="section-title">楼栋维度工期对比（计划 / 优化 / 实际）</h2>
          <div v-if="buildingStats.length > 0" class="h-72">
            <VChart :option="buildingOption" autoresize class="w-full h-full" />
          </div>
          <ChartEmptyState v-else icon="apartment" title="暂无楼栋数据" />
        </section>
      </div>

      <!-- 逐工序对照表 -->
      <section class="panel p-4 flex flex-col gap-3">
        <div class="flex items-center justify-between gap-3 flex-wrap">
          <h2 class="section-title">逐工序进度对照</h2>
          <label class="flex items-center gap-2 text-xs text-fg-muted">
            楼栋
            <select v-model="buildingFilter" class="select select-xs select-bordered" aria-label="选择楼栋">
              <option value="全部">全部楼栋</option>
              <option v-for="b in buildings" :key="b" :value="b">{{ b }}</option>
            </select>
          </label>
        </div>
        <div class="overflow-auto max-h-96">
          <table class="table table-sm">
            <thead class="sticky top-0 bg-base-100">
              <tr>
                <th>楼栋</th>
                <th>工序</th>
                <th>计划（天）</th>
                <th>优化（天）</th>
                <th>实际</th>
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
                </td>
                <td class="text-xs whitespace-nowrap">
                  <template v-if="t.optStartDay != null">
                    {{ fmtDateOfDay(t.optStartDay) }} ~ {{ fmtDateOfDay(t.optEndDay) }}
                  </template>
                  <template v-else>—</template>
                </td>
                <td class="text-xs whitespace-nowrap">
                  <template v-if="t.actualStartDate">
                    {{ t.actualStartDate }} ~ {{ t.actualCompletionDate ?? '进行中' }}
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
          计划/优化日期按锚点 {{ data?.anchorDate }} 与相对天数换算；实际日期取自工序进度记录。
        </p>
      </section>
    </template>
  </div>
</template>
