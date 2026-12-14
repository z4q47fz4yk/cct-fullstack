<script setup lang="ts">
/**
 * 碳排数据看板 - 全屏深色大屏（项目 → 区块 → 楼栋 空间下钻）
 *
 * 三栏：左 340（当前空间信息 · 碳排放构成 · 累计碳排放）
 *      中自适应（六指标长条 · 项目图片 / 优化图表，跨第一二行通栏）
 *      右 380（项目横向对比 · 用能碳排趋势 · 重点用能分布）
 * 底行：累计碳排放 · 物化碳排趋势（计划/活动双系列） · 重点用能分布
 *
 * 数据：useCarbonStats（支持 blockId/buildingId 空间过滤）、
 *      useCarbonScopeStats（空间分布聚合）、useStructureApi（区块/楼栋结构树）、
 *      跨项目工期/成本/碳排放雷达对比、usePlanApi（基线横道）。
 * 进入本页临时切深色主题，离开恢复；图表经 getThemeColors() 取色。
 */
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import VChart from 'vue-echarts'
import { use } from 'echarts/core'
import { BarChart, LineChart, PieChart, RadarChart, ScatterChart } from 'echarts/charts'
import { GridComponent, TooltipComponent, LegendComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import { useQuery } from '@pinia/colada'
import {
  useCarbonScopeStats,
  useCarbonStats,
  type CarbonScopeFilter,
} from '@/composables/useCarbonStats'
import { usePlanApi } from '@/composables/usePlanApi'
import { useProjectApi } from '@/composables/useProjectApi'
import { useProjectContext } from '@/composables/useProjectContext'
import { useStructureApi } from '@/composables/useStructureApi'
import { useWeatherApi } from '@/composables/useWeatherApi'
import { loadProjectExtras } from '@/utils/projectExtras'
import { getThemeColors, withOpacity, refreshThemeColors } from '@/utils/themeColors'
import { fmtNumber } from '@/utils/format'
import { usageStageOf } from '@/utils/usageStage'
import { listOptimizeRecordsQuery, listOptimizeRecordResultQuery } from '@/client/@pinia/colada.gen'
import { Carbon, Plan, Task } from '@/client'
import type {
  CarbonScopeStat,
  CarbonUsageStat,
  ProjectResp,
  ResourceCategory,
} from '@/client/types.gen'
import SegmentControl from '@/components/common/SegmentControl.vue'
import BaseModal from '@/components/ui/BaseModal.vue'
import type { ProjectCompareItem, SpaceBarItem } from '@/types/statistics'

use([
  BarChart,
  LineChart,
  PieChart,
  RadarChart,
  ScatterChart,
  GridComponent,
  TooltipComponent,
  LegendComponent,
  CanvasRenderer,
])

definePage({
  meta: {
    title: '碳排数据看板',
    showInNav: false,
    parentName: '/project/[projectId]/statistics',
    navOrder: 1,
    fullscreen: true,
  },
})

// ─── 临时深色主题 ─────────────────────────────────────────
const previousTheme = ref<string | null>(null)
onMounted(() => {
  previousTheme.value = document.documentElement.dataset.theme ?? null
  document.documentElement.dataset.theme = 'starglass'
  refreshThemeColors()
})
onBeforeUnmount(() => {
  if (previousTheme.value) document.documentElement.dataset.theme = previousTheme.value
  else delete document.documentElement.dataset.theme
  refreshThemeColors()
})

// ─── 时钟 ────────────────────────────────────────────────
const now = ref(new Date())
let clockTimer: number | undefined
onMounted(() => {
  clockTimer = window.setInterval(() => (now.value = new Date()), 1000)
})
onBeforeUnmount(() => {
  if (clockTimer !== undefined) window.clearInterval(clockTimer)
})
const dateText = computed(() =>
  now.value.toLocaleString('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  }),
)

// ─── 空间层级下钻状态（项目 → 区块 → 楼栋） ─────────────────
const { project, projects } = useProjectApi()
const { currentProjectId } = useProjectContext()
const { plan } = usePlanApi()
const { weather } = useWeatherApi()
const router = useRouter()

type SpaceScope =
  | { level: 'project' }
  | { level: 'block'; blockId: number }
  | { level: 'building'; blockId: number | null; buildingId: number }

const spaceScope = ref<SpaceScope>({ level: 'project' })
const { blocks, buildings } = useStructureApi()
const { items: scopeItems } = useCarbonScopeStats()

const scopeFilter = computed<CarbonScopeFilter>(() =>
  spaceScope.value.level === 'building'
    ? { buildingId: spaceScope.value.buildingId }
    : spaceScope.value.level === 'block'
      ? { blockId: spaceScope.value.blockId }
      : {},
)

const currentBlock = computed(() => {
  const s = spaceScope.value
  return s.level !== 'project' ? (blocks.value.find((b) => b.id === s.blockId) ?? null) : null
})
const currentBuilding = computed(() => {
  const s = spaceScope.value
  return s.level === 'building'
    ? (buildings.value.find((b) => b.id === s.buildingId) ?? null)
    : null
})

function drillToProject() {
  spaceScope.value = { level: 'project' }
}
function drillToBlock(blockId: number) {
  spaceScope.value = { level: 'block', blockId }
}
function drillToBuilding(blockId: number | null, buildingId: number) {
  spaceScope.value = { level: 'building', blockId, buildingId }
}
function drillUp() {
  if (spaceScope.value.level === 'building') {
    spaceScope.value =
      spaceScope.value.blockId != null
        ? { level: 'block', blockId: spaceScope.value.blockId }
        : { level: 'project' }
  } else if (spaceScope.value.level === 'block') {
    spaceScope.value = { level: 'project' }
  }
}

// 顶部空间级联选择器
const blockSelectValue = computed<string>({
  get: () =>
    spaceScope.value.level !== 'project' && spaceScope.value.blockId != null
      ? String(spaceScope.value.blockId)
      : '',
  set: (v) => {
    if (!v) drillToProject()
    else drillToBlock(Number(v))
  },
})
const buildingOptions = computed(() => {
  const s = spaceScope.value
  if (s.level === 'project' || s.blockId == null) return []
  return buildings.value.filter((b) => b.blockId === s.blockId)
})
const buildingSelectValue = computed<string>({
  get: () => {
    const s = spaceScope.value
    return s.level === 'building' ? String(s.buildingId) : ''
  },
  set: (v) => {
    const s = spaceScope.value
    if (v && s.level !== 'project') {
      drillToBuilding(s.blockId, Number(v))
    } else {
      drillUp()
    }
  },
})
function onBuildingSelectChange(e: Event) {
  const v = (e.target as HTMLSelectElement).value
  if (!v) drillUp()
  else if (spaceScope.value.level !== 'project') {
    drillToBuilding(spaceScope.value.blockId, Number(v))
  }
}

// 切换项目时回到项目总览层级
watch(
  () => currentProjectId.value,
  () => {
    spaceScope.value = { level: 'project' }
  },
)

// ─── 数据（全部随空间下钻过滤） ───────────────────────────
const { totalEmissionTon, byMonth, byCategory, byBucket, byResource, periodItems } = useCarbonStats(
  { scope: () => scopeFilter.value },
)
const dayStats = useCarbonStats({
  granularity: () => 'day',
  scope: () => scopeFilter.value,
})
const plannedMonthStats = useCarbonStats({
  usageType: 'PLANNED',
  scope: () => scopeFilter.value,
})

/** 当前天气：晴 / 降水 + 温度（无数据显 —） */
const weatherToday = computed(() => {
  const today = now.value.toISOString().slice(0, 10)
  const list = weather.value ?? []
  return list.find((w) => w.date === today) ?? list[list.length - 1] ?? null
})
const weatherText = computed(() => {
  const w = weatherToday.value
  if (!w) return '—'
  const rainy = (w.precipitationMm ?? 0) >= 0.1
  const temp = w.temperatureC === null || w.temperatureC === undefined ? '' : ` ${w.temperatureC}℃`
  return `${rainy ? '降水' : '晴'}${temp}`
})
/** 时间点（HH:MM） */
const timePoint = computed(() =>
  now.value.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', hour12: false }),
)

const projectOptions = computed(() =>
  (projects.value ?? []).map((p) => ({ value: String(p.id), label: p.name })),
)
const currentProjectIdStr = computed(() =>
  project.value?.id != null ? String(project.value.id) : '',
)
function switchProject(id: string) {
  if (id && id !== currentProjectIdStr.value) router.push(`/project/${id}/statistics`)
}
function goBack() {
  const id = project.value?.id
  router.push(id != null ? `/project/${id}/settings/info` : '/')
}

const projectImage = ref('')
function refreshProjectImage() {
  projectImage.value =
    project.value?.image_data ?? loadProjectExtras(project.value?.id).image_data ?? ''
}
watch(() => [project.value?.id, project.value?.image_data], refreshProjectImage, {
  immediate: true,
})

// ─── 阶段槽位（固定顺序：建材生产 / 建材运输 / 建筑建造） ──
type StageSlot = 'production' | 'transport' | 'construction'
const STAGE_ORDER: Array<{ slot: StageSlot; label: string }> = [
  { slot: 'production', label: '建材生产' },
  { slot: 'transport', label: '建材运输' },
  { slot: 'construction', label: '建筑建造' },
]

/** 当前空间建筑面积（m²）：楼栋 → 区块（地上+地下）→ 项目 */
const scopeArea = computed<number | null>(() => {
  if (currentBuilding.value) {
    const b = currentBuilding.value
    return (
      b.buildingArea ??
      ((b.abovegroundBuildingArea ?? 0) + (b.undergroundBuildingArea ?? 0) || null)
    )
  }
  if (currentBlock.value) {
    const b = currentBlock.value
    const sum = (b.abovegroundBuildingArea ?? 0) + (b.undergroundBuildingArea ?? 0)
    return sum > 0 ? sum : null
  }
  const p = project.value
  if (!p) return null
  return (
    p.building_area ??
    ((p.aboveground_building_area ?? 0) + (p.underground_building_area ?? 0) || null)
  )
})

/** 按统一资源归因口径（usageStageOf）统计当前空间三阶段排放（t） */
function sumStages(
  items: Array<{ resourceName: string; category: ResourceCategory; emission: number }>,
) {
  const sums: Record<StageSlot, number> = { production: 0, transport: 0, construction: 0 }
  for (const it of items) {
    const st = usageStageOf(it.resourceName, it.category)
    if (st === 'production' || st === 'transport' || st === 'construction') {
      sums[st] += it.emission / 1000
    }
  }
  return sums
}

const stageTotals = computed(() => sumStages(periodItems.value))

// ─── 六指标长条 ──────────────────────────────────────────
const intensityKg = computed(() => {
  const area = scopeArea.value
  if (!area || area <= 0) return null
  return Math.round((totalEmissionTon.value * 1000) / area)
})
/** 边际减排成本（元/tCO₂e）：由最新 Pareto 最低碳排解相对基线的增量成本 / 减排量计算 */
const marginalAbatementCost = computed<number | null>(() => {
  const base = plan.value
  const sols = solutions.value
  if (!base || sols.length === 0) return null
  const minSol = sols.reduce((a, b) => (a.emission < b.emission ? a : b))
  const savedT = (base.totalEmission - minSol.emission) / 1000
  if (savedT <= 0) return null
  return (minSol.cost - base.totalCost) / savedT
})

const kpis = computed(() => {
  const C = dashBase.value
  return [
    {
      label: '建筑面积',
      value: scopeArea.value === null ? '—' : fmtNumber(scopeArea.value, 0),
      unit: 'm²',
      icon: 'domain',
      color: '#e0f2fe',
    },
    {
      label: '累计碳排放',
      value: fmtNumber(totalEmissionTon.value, 1),
      unit: 'tCO₂e',
      icon: 'eco',
      color: C.cyan,
    },
    {
      label: '碳排强度',
      value: intensityKg.value === null ? '—' : fmtNumber(intensityKg.value, 0),
      unit: 'kgCO₂e/m²',
      icon: 'speed',
      color: C.emerald,
    },
    {
      label: '优化工期',
      value: plan.value ? fmtNumber(plan.value.totalDuration, 0) : '—',
      unit: plan.value ? '天' : '',
      icon: 'schedule',
      color: C.amber,
    },
    {
      label: '优化成本',
      value: plan.value ? fmtNumber(plan.value.totalCost / 10000, 0) : '—',
      unit: plan.value ? '万元' : '',
      icon: 'payments',
      color: C.blue,
    },
    {
      label: '边际减排成本',
      value: marginalAbatementCost.value === null ? '—' : fmtNumber(marginalAbatementCost.value, 0),
      unit: marginalAbatementCost.value === null ? '' : '元/t',
      icon: 'trending_down',
      color: C.green,
    },
  ]
})

// ─── 累计碳排放（当前空间 + 阶段指标对比 + 超标状态） ──────
const emissionLimit = computed<number | null>(() => {
  if (currentBuilding.value) return currentBuilding.value.constructionCarbonEmissionLimit
  if (currentBlock.value) {
    const limits = buildings.value
      .filter((b) => b.blockId === currentBlock.value!.id)
      .map((b) => b.constructionCarbonEmissionLimit)
      .filter((v): v is number => v != null)
    return limits.length > 0 ? limits.reduce((s, v) => s + v, 0) : null
  }
  return project.value?.construction_carbon_emission_limit ?? null
})
const overLimit = computed(
  () => emissionLimit.value !== null && totalEmissionTon.value > emissionLimit.value,
)

/** 看板统一阶段配色：建材生产=青、建材运输=翠绿、施工建造=紫 */
function stageColorOf(slot: StageSlot): string {
  const C = getThemeColors()
  if (slot === 'production') return C.cyan
  if (slot === 'transport') return C.emerald
  return C.violet
}

const stageRows = computed(() => {
  const total = totalEmissionTon.value
  return STAGE_ORDER.map(({ slot, label }) => {
    const valueT = stageTotals.value[slot]
    return {
      slot,
      name: label,
      valueT,
      color: stageColorOf(slot),
      pct: total > 0 ? Math.round((valueT / total) * 100) : 0,
    }
  })
})

// ─── 碳排放构成：阶段 / 空间 / 资源 切换 ──────────────────
const compositionMode = ref<'stage' | 'space' | 'resource'>('stage')
const COMPOSITION_OPTIONS = [
  { value: 'stage', label: '阶段' },
  { value: 'space', label: '空间' },
  { value: 'resource', label: '资源' },
] as const

/** 空间分布饼/图片打点通用行：汇总某空间下所有资源记录 */
function buildSpaceBar(
  key: string,
  name: string,
  scopeType: SpaceBarItem['scopeType'],
  blockId: number | null,
  buildingId: number | null,
  rows: CarbonScopeStat[],
  area: number | null,
  limitT: number | null = null,
): SpaceBarItem {
  const emissionT = rows.reduce((s, r) => s + r.emission, 0) / 1000
  return {
    key,
    name,
    scopeType,
    blockId,
    buildingId,
    emissionT,
    stages: sumStages(rows),
    area,
    intensityKg: area && area > 0 ? Math.round((emissionT * 1000) / area) : null,
    limitT,
  }
}

/** 当前层级的下一级空间列表（项目 → 区块；区块 → 楼栋 + 区块直挂） */
const childSpaceBars = computed<SpaceBarItem[]>(() => {
  const rows = scopeItems.value
  if (spaceScope.value.level === 'project') {
    const blkRows = blocks.value.map((blk) => {
      const matched = rows.filter((r) => r.blockId === blk.id)
      const areaSum = (blk.abovegroundBuildingArea ?? 0) + (blk.undergroundBuildingArea ?? 0)
      return buildSpaceBar(
        `block-${blk.id}`,
        blk.name,
        'block',
        blk.id,
        null,
        matched,
        areaSum > 0 ? areaSum : null,
      )
    })
    const unassigned = buildSpaceBar(
      'unassigned',
      '项目级（未关联）',
      'unassigned',
      null,
      null,
      rows.filter((r) => r.scopeType === 'unassigned'),
      null,
    )
    return [...blkRows, unassigned].sort((a, b) => b.emissionT - a.emissionT)
  }
  if (spaceScope.value.level === 'block') {
    const bid = spaceScope.value.blockId
    const bldRows = buildings.value
      .filter((b) => b.blockId === bid)
      .map((b) =>
        buildSpaceBar(
          `bld-${b.id}`,
          b.name,
          'building',
          bid,
          b.id,
          rows.filter((r) => r.buildingId === b.id),
          b.buildingArea,
          b.constructionCarbonEmissionLimit,
        ),
      )
    const direct = buildSpaceBar(
      `blk-direct-${bid}`,
      '区块直挂工序',
      'block',
      bid,
      null,
      rows.filter((r) => r.scopeType === 'block' && r.blockId === bid),
      null,
    )
    return [...bldRows, direct]
      .filter((r) => r.buildingId != null || r.emissionT > 0)
      .sort((a, b) => b.emissionT - a.emissionT)
  }
  return []
})

const compositionData = computed(() => {
  if (compositionMode.value === 'stage') {
    return STAGE_ORDER.map(({ slot, label }) => ({
      key: slot,
      name: label,
      kg: stageTotals.value[slot] * 1000,
      blockId: null,
      buildingId: null,
      scopeType: 'unassigned' as const,
    })).filter((i) => i.kg > 0)
  }
  if (compositionMode.value === 'space' && spaceScope.value.level !== 'building') {
    return childSpaceBars.value
      .filter((b) => b.emissionT > 0)
      .map((b) => ({
        key: b.key,
        name: b.name,
        kg: b.emissionT * 1000,
        blockId: b.blockId,
        buildingId: b.buildingId,
        scopeType: b.scopeType,
      }))
  }
  // 资源：按排放 Top8 + 其他
  const sorted = [...byResource.value].sort((a, b) => b.emissionKg - a.emissionKg)
  const top = sorted.slice(0, 8).map((r) => ({
    key: `res-${r.resourceId}`,
    name: r.resourceName,
    kg: r.emissionKg,
    blockId: null,
    buildingId: null,
    scopeType: 'unassigned' as const,
  }))
  const restKg = sorted.slice(8).reduce((s, r) => s + r.emissionKg, 0)
  if (restKg > 0)
    top.push({
      key: 'res-other',
      name: '其他',
      kg: restKg,
      blockId: null,
      buildingId: null,
      scopeType: 'unassigned' as const,
    })
  return top
})

const compositionOption = computed(() => {
  const C = getThemeColors()
  const items = compositionData.value.filter((i) => i.kg > 0)
  if (items.length === 0) return {}
  const palette = [C.cyan, C.blue, C.emerald, C.amber, C.violet, C.purple, C.teal, C.orange, C.rose]
  return {
    backgroundColor: 'transparent',
    tooltip: {
      trigger: 'item',
      backgroundColor: withOpacity(C.surfaceDeep, 0.95),
      borderColor: withOpacity(C.primary, 0.3),
      textStyle: { color: C.baseContent },
      formatter: (p: { name: string; value: number; percent: number }) =>
        `${p.name}<br/>${fmtNumber(p.value / 1000, 2)} t · ${p.percent}%`,
    },
    legend: {
      orient: 'vertical',
      right: 4,
      top: 'middle',
      textStyle: { color: withOpacity(C.baseContent, 0.65), fontSize: legendFontSize.value },
    },
    series: [
      {
        type: 'pie' as const,
        radius: ['46%', '70%'],
        center: ['36%', '50%'],
        avoidLabelOverlap: true,
        label: { show: false },
        data: items.map((i, idx) => ({
          name: i.name,
          value: Math.round(i.kg),
          itemStyle: {
            color:
              compositionMode.value === 'stage'
                ? stageColorOf(i.key as StageSlot)
                : palette[idx % palette.length],
          },
        })),
      },
    ],
  }
})

// ─── 方案推荐（最新成功运行的 Pareto 解集） ───────────────
const runsQuery = useQuery(() => ({
  ...listOptimizeRecordsQuery({
    path: { project_id: currentProjectId.value! },
    query: { per_page: 50 },
  }),
  enabled: currentProjectId.value !== null,
}))

const latestSuccessRunId = computed(() => {
  const runs = runsQuery.state.value?.data?.items ?? []
  const ok = runs.filter((r) => r.status === 'SUCCESS')
  ok.sort((a, b) => (b.createdAt ?? '').localeCompare(a.createdAt ?? ''))
  return ok[0]?.id ?? null
})

const solutionsQuery = useQuery(() => ({
  ...listOptimizeRecordResultQuery({
    path: { project_id: currentProjectId.value!, id: latestSuccessRunId.value! },
    query: { per_page: 100 },
  }),
  enabled: currentProjectId.value !== null && latestSuccessRunId.value !== null,
}))

const solutions = computed(() => solutionsQuery.state.value?.data?.items ?? [])

/** 方案行：P-编号 / 工期 / 成本 / 碳排 / 结论（最少碳排 = 推荐） */
const schemeRows = computed(() => {
  if (solutions.value.length > 0) {
    const minEmission = Math.min(...solutions.value.map((s) => s.emission))
    return solutions.value.slice(0, 4).map((s) => ({
      id: s.id,
      name: `P-${s.id}`,
      duration: s.duration,
      costWan: s.cost / 10000,
      emissionT: s.emission / 1000,
      recommended: s.emission === minEmission,
    }))
  }
  if (plan.value) {
    return [
      {
        id: plan.value.id,
        name: '当前基线',
        duration: plan.value.totalDuration,
        costWan: plan.value.totalCost / 10000,
        emissionT: plan.value.totalEmission / 1000,
        recommended: true,
      },
    ]
  }
  return []
})

// ─── 中栏展示：空间看图（图片+标签打点，默认） / 优化图表 ──
const showcaseMode = ref<'space' | 'chart'>('space')
const SHOWCASE_OPTIONS = [
  { value: 'space', label: '项目图片' },
  { value: 'chart', label: '优化图表' },
] as const
const chartMode = ref<'gantt' | 'scatter' | 'compare'>('gantt')
const CHART_OPTIONS = [
  { value: 'gantt', label: '横道图' },
  { value: 'scatter', label: '散点图' },
  { value: 'compare', label: '方案对比' },
] as const

const dashBase = computed(() => getThemeColors())

// ─── 项目横向对比：系统内各项目 工期 / 成本 / 碳排放 雷达图 ───
const COMPARE_LIMIT = 6
const compareProjects = computed<ProjectResp[]>(() =>
  [...(projects.value ?? [])]
    .sort((a, b) =>
      a.id === currentProjectId.value ? -1 : b.id === currentProjectId.value ? 1 : a.id - b.id,
    )
    .slice(0, COMPARE_LIMIT),
)
const compareProjectIds = computed(() => compareProjects.value.map((p) => p.id).join(','))

async function fetchProjectCompareRow(p: ProjectResp): Promise<ProjectCompareItem> {
  const pid = p.id
  const [sched, carbon, planResp] = await Promise.all([
    Task.getScheduleStats({ path: { project_id: pid }, throwOnError: true })
      .then((r) => r.data)
      .catch(() => null),
    Carbon.getResourceUsageCarbonStats({
      path: { project_id: pid },
      query: { usageType: 'ACTUAL', granularity: 'month' },
      throwOnError: true,
    })
      .then((r) => r.data)
      .catch(() => null),
    Plan.getPlan({ path: { project_id: pid }, throwOnError: true })
      .then((r) => r.data)
      .catch(() => null),
  ])
  const items = carbon?.items ?? []
  const actualCost = items.reduce((s, i) => s + (i.cost ?? 0), 0)
  const actualEmission = items.reduce((s, i) => s + i.emission, 0)
  return {
    projectId: pid,
    name: p.name,
    durationDays:
      (sched?.criticalDuration ?? 0) > 0
        ? sched!.criticalDuration
        : (planResp?.totalDuration ?? sched?.totalDuration ?? 0),
    costWan: (actualCost > 0 ? actualCost : (planResp?.totalCost ?? 0)) / 10000,
    emissionT: (actualEmission !== 0 ? actualEmission : (planResp?.totalEmission ?? 0)) / 1000,
  }
}

const compareQuery = useQuery(() => ({
  key: ['dashboard-project-compare', currentProjectId.value, compareProjectIds.value],
  enabled: compareProjects.value.length > 0,
  staleTime: 60_000,
  query: () => Promise.all(compareProjects.value.map(fetchProjectCompareRow)),
}))

const compareRows = computed<ProjectCompareItem[]>(() => compareQuery.state.value?.data ?? [])
const currentCompareRow = computed<ProjectCompareItem | null>(() => {
  const hit = compareRows.value.find((r) => r.projectId === currentProjectId.value)
  if (hit) return hit
  // 接口未返回前先用当前项目已加载数据兜底展示
  if (currentProjectId.value == null) return null
  return {
    projectId: currentProjectId.value,
    name: project.value?.name ?? '当前项目',
    durationDays: plan.value?.totalDuration ?? 0,
    costWan: plan.value ? plan.value.totalCost / 10000 : 0,
    emissionT: totalEmissionTon.value,
  }
})

const showCompareModal = ref(false)

function buildCompareRadarOption(expanded = false) {
  const C = dashBase.value
  const rows = compareRows.value
  if (rows.length === 0) return {}
  const maxOf = (pick: (r: ProjectCompareItem) => number) => Math.max(1, ...rows.map(pick)) * 1.2
  const palette = [C.cyan, C.blue, C.emerald, C.amber, C.violet, C.rose]
  return {
    backgroundColor: 'transparent',
    tooltip: {
      trigger: 'item',
      backgroundColor: withOpacity(C.surfaceDeep, 0.95),
      borderColor: withOpacity(C.primary, 0.3),
      textStyle: { color: C.baseContent },
      formatter: (p: { name: string; value: number[] }) => {
        const [d, c, e] = p.value
        return [
          `<b>${p.name}</b>`,
          `工期：${fmtNumber(d ?? 0, 0)} 天`,
          `成本：${fmtNumber(c ?? 0, 1)} 万元`,
          `碳排放：${fmtNumber(e ?? 0, 1)} tCO₂e`,
        ].join('<br/>')
      },
    },
    legend: {
      orient: 'vertical' as const,
      right: expanded ? 16 : 0,
      top: 'middle',
      itemWidth: 10,
      itemHeight: 8,
      itemGap: expanded ? 12 : 6,
      tooltip: { show: true },
      formatter: expanded
        ? (name: string) => (name.length > 12 ? `${name.slice(0, 11)}…` : name)
        : (name: string) => (name.length > 6 ? `${name.slice(0, 5)}…` : name),
      textStyle: { color: '#d6ecff', fontSize: expanded ? 12 : 10.5 },
      pageIconColor: C.cyan,
      pageTextStyle: { color: '#d6ecff' },
    },
    radar: {
      indicator: [
        { name: '工期(天)', max: maxOf((r) => r.durationDays) },
        { name: '成本(万元)', max: maxOf((r) => r.costWan) },
        { name: '碳排放(t)', max: maxOf((r) => r.emissionT) },
      ],
      radius: expanded ? '72%' : '78%',
      center: expanded ? ['38%', '52%'] : ['35%', '52%'],
      splitNumber: 4,
      axisName: { color: '#e2f2ff', fontSize: expanded ? 12 : 11, fontWeight: 500 },
      splitArea: { areaStyle: { color: ['rgb(255 255 255 / 0.02)', 'rgb(255 255 255 / 0.04)'] } },
      splitLine: { lineStyle: { color: withOpacity(C.cyan, 0.14) } },
      axisLine: { lineStyle: { color: withOpacity(C.cyan, 0.2) } },
    },
    series: [
      {
        type: 'radar' as const,
        symbolSize: expanded ? 5 : 4,
        data: rows.map((r, idx) => {
          const isCurrent = r.projectId === currentProjectId.value
          const color = palette[idx % palette.length]!
          return {
            name: r.name,
            value: [
              Math.round(r.durationDays),
              Math.round(r.costWan * 10) / 10,
              Math.round(r.emissionT * 10) / 10,
            ],
            lineStyle: {
              color,
              width: isCurrent ? 2.5 : 1.3,
              type: isCurrent ? ('solid' as const) : ('dashed' as const),
              shadowBlur: isCurrent ? 8 : 0,
              shadowColor: withOpacity(color, 0.4),
            },
            itemStyle: { color },
            areaStyle: { color: withOpacity(color, isCurrent ? 0.24 : 0.06) },
          }
        }),
      },
    ],
  }
}

const compareRadarOption = computed(() => buildCompareRadarOption(false))
const compareRadarExpandedOption = computed(() => buildCompareRadarOption(true))

/** 楼栋级：三阶段实际碳排 vs 楼栋阶段碳排指标（无指标时仅显示实际） */
const buildingLimitOption = computed(() => {
  const C = dashBase.value
  const b = currentBuilding.value
  if (!b) return {}
  const actuals = STAGE_ORDER.map(({ slot }) => Math.round(stageTotals.value[slot] * 100) / 100)
  const limits = [
    b.carbonEmissionLimitProduction,
    b.carbonEmissionLimitTransport,
    b.carbonEmissionLimitConstruction,
  ]
  const hasLimit = limits.some((v) => v != null) || b.constructionCarbonEmissionLimit != null
  const names = [...STAGE_ORDER.map((s) => s.label), '施工阶段合计']
  const actualData = [...actuals, Math.round(totalEmissionTon.value * 100) / 100]
  const limitData = [...limits, b.constructionCarbonEmissionLimit]
  return {
    backgroundColor: 'transparent',
    grid: { left: 56, right: 28, top: 42, bottom: 32 },
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      backgroundColor: withOpacity(C.surfaceDeep, 0.95),
      borderColor: withOpacity(C.primary, 0.3),
      textStyle: { color: C.baseContent },
      valueFormatter: (v: number) => (v == null ? '未设置' : `${fmtNumber(v, 2)} tCO₂e`),
    },
    legend: {
      top: 0,
      textStyle: { color: withOpacity(C.baseContent, 0.65), fontSize: 11 },
    },
    xAxis: {
      type: 'category' as const,
      data: names,
      axisLabel: { color: withOpacity(C.baseContent, 0.7) },
      axisLine: { lineStyle: { color: withOpacity(C.label, 0.25) } },
    },
    yAxis: {
      type: 'value' as const,
      name: 'tCO₂e',
      nameTextStyle: { color: withOpacity(C.baseContent, 0.5) },
      splitLine: { lineStyle: { color: withOpacity(C.label, 0.1) } },
      axisLabel: { color: withOpacity(C.baseContent, 0.6) },
    },
    series: [
      {
        name: '实际碳排',
        type: 'bar' as const,
        barMaxWidth: 34,
        itemStyle: {
          borderRadius: [4, 4, 0, 0],
          color: (p: { dataIndex: number }) => {
            const slot = STAGE_ORDER[p.dataIndex]?.slot
            const base = slot ? stageColorOf(slot) : C.amber
            return {
              type: 'linear' as const,
              x: 0,
              y: 0,
              x2: 0,
              y2: 1,
              colorStops: [
                { offset: 0, color: base },
                { offset: 1, color: withOpacity(base, 0.55) },
              ],
            }
          },
        },
        data: actualData,
      },
      ...(hasLimit
        ? [
            {
              name: '碳排指标',
              type: 'bar' as const,
              barMaxWidth: 34,
              itemStyle: {
                borderRadius: [4, 4, 0, 0],
                color: withOpacity(C.amber, 0.75),
                borderColor: C.amber,
                borderWidth: 1,
                borderType: 'dashed' as const,
              },
              data: limitData,
            },
          ]
        : []),
    ],
  }
})

// ─── 图例字号自适应屏幕（以 1920px 宽为基准 12px，限幅 10–16） ──
const legendFontSize = ref(12)
function updateLegendFontSize() {
  legendFontSize.value = Math.min(16, Math.max(10, Math.round(window.innerWidth / 160)))
}
onMounted(updateLegendFontSize)
window.addEventListener('resize', updateLegendFontSize)
onBeforeUnmount(() => window.removeEventListener('resize', updateLegendFontSize))

/** 横道图：基线方案分工序横道（渐变配色；工序较多时支持滚动） */
const GANTT_BAR_GRADIENTS: Array<[string, string]> = [
  ['#22d3ee', '#2563eb'],
  ['#34d399', '#0d9488'],
  ['#a78bfa', '#6366f1'],
  ['#fbbf24', '#f59e0b'],
  ['#38bdf8', '#0284c7'],
]

const ganttOption = computed(() => {
  const C = dashBase.value
  const tasks = [...(plan.value?.tasks ?? [])].sort((a, b) => a.start - b.start)
  if (tasks.length === 0) return {}
  const minStart = Math.min(...tasks.map((t) => t.start))
  const maxEnd = Math.max(...tasks.map((t) => t.start + t.duration))
  const totalSpan = Math.max(maxEnd - minStart, 1)
  const visibleCount = 6
  const needScroll = tasks.length > visibleCount
  const endPct = Math.min(100, (visibleCount / tasks.length) * 100)
  const spanPct = (visibleCount / tasks.length) * 100
  return {
    backgroundColor: 'transparent',
    grid: {
      left: 10,
      right: needScroll ? 30 : 20,
      top: 16,
      bottom: needScroll ? 48 : 32,
      containLabel: true,
    },
    tooltip: {
      trigger: 'item',
      confine: true,
      backgroundColor: withOpacity(C.surfaceDeep, 0.95),
      borderColor: withOpacity(C.primary, 0.3),
      textStyle: { color: C.baseContent },
      formatter: (p: { seriesIndex: number; dataIndex: number }) => {
        if (p.seriesIndex !== 1) return ''
        const t = tasks[p.dataIndex]
        if (!t) return ''
        return `<b>${t.code} ${t.name}</b><br/>开始：第 ${t.start - minStart} 天<br/>结束：第 ${t.start - minStart + t.duration} 天<br/>工期：${t.duration} 天`
      },
    },
    dataZoom: needScroll
      ? [
          {
            type: 'slider' as const,
            yAxisIndex: 0,
            right: 4,
            bottom: 6,
            width: 10,
            start: 0,
            end: endPct,
            minSpan: spanPct,
            maxSpan: spanPct,
            borderColor: 'transparent',
            backgroundColor: 'rgba(255,255,255,0.05)',
            fillerColor: 'rgba(46,230,255,0.2)',
            handleStyle: { color: C.cyan, borderColor: 'transparent' },
            moveHandleStyle: { color: C.cyan },
            emphasis: { moveHandleStyle: { color: '#7ef3ff' } },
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
    xAxis: {
      type: 'value' as const,
      min: 0,
      max: totalSpan,
      name: '天',
      nameTextStyle: { color: withOpacity(C.baseContent, 0.45), fontSize: 10 },
      axisLabel: {
        color: withOpacity(C.baseContent, 0.6),
        fontSize: 11,
        hideOverlap: true,
        formatter: (v: number) => `${v}`,
      },
      splitLine: { lineStyle: { color: withOpacity(C.label, 0.1) } },
    },
    yAxis: {
      type: 'category' as const,
      inverse: true,
      data: tasks.map((t) => `${t.code} ${t.name}`),
      axisLabel: {
        color: withOpacity(C.baseContent, 0.75),
        fontSize: 11,
        width: 124,
        overflow: 'truncate' as const,
      },
      axisLine: { show: false },
      axisTick: { show: false },
    },
    series: [
      {
        type: 'bar' as const,
        stack: 'gantt',
        silent: true,
        barWidth: 14,
        itemStyle: { color: 'transparent' },
        data: tasks.map((t) => t.start - minStart),
      },
      {
        type: 'bar' as const,
        stack: 'gantt',
        barWidth: 14,
        showBackground: true,
        backgroundStyle: { color: 'rgba(255,255,255,0.03)', borderRadius: 4 },
        itemStyle: {
          borderRadius: [0, 4, 4, 0],
          shadowBlur: 6,
          shadowColor: 'rgba(34,211,238,0.25)',
          color: (p: { dataIndex: number }) => {
            const [from, to] = GANTT_BAR_GRADIENTS[p.dataIndex % GANTT_BAR_GRADIENTS.length]!
            return {
              type: 'linear' as const,
              x: 0,
              y: 0,
              x2: 1,
              y2: 0,
              colorStops: [
                { offset: 0, color: from },
                { offset: 1, color: to },
              ],
            }
          },
        },
        data: tasks.map((t) => t.duration),
      },
    ],
  }
})

/** 散点图：x=工期，y=碳排，气泡标注成本；最少碳排高亮 */
const scatterOption = computed(() => {
  const C = dashBase.value
  const items = solutions.value
  if (items.length === 0) return {}
  const minEmission = Math.min(...items.map((s) => s.emission))
  return {
    backgroundColor: 'transparent',
    grid: { left: 52, right: 24, top: 30, bottom: 30 },
    tooltip: {
      trigger: 'item',
      backgroundColor: withOpacity(C.surfaceDeep, 0.95),
      borderColor: withOpacity(C.primary, 0.3),
      textStyle: { color: C.baseContent },
      formatter: (p: { data: [number, number, number, number] }) => {
        const [duration, emissionT, costWan, id] = p.data
        return `<b>P-${id}</b><br/>工期：${duration} 天<br/>碳排：${fmtNumber(emissionT, 1)} t<br/>成本：${fmtNumber(costWan, 0)} 万元`
      },
    },
    xAxis: {
      type: 'value' as const,
      name: '工期（天）',
      nameTextStyle: { color: withOpacity(C.baseContent, 0.5) },
      axisLabel: { color: withOpacity(C.baseContent, 0.6) },
      splitLine: { lineStyle: { color: withOpacity(C.label, 0.1) } },
    },
    yAxis: {
      type: 'value' as const,
      name: '碳排放（tCO₂e）',
      nameTextStyle: { color: withOpacity(C.baseContent, 0.5) },
      axisLabel: { color: withOpacity(C.baseContent, 0.6) },
      splitLine: { lineStyle: { color: withOpacity(C.label, 0.1) } },
    },
    series: [
      {
        type: 'scatter' as const,
        symbolSize: 14,
        itemStyle: {
          color: (p: { data: [number, number, number, number] }) =>
            p.data[1] * 1000 === minEmission ? C.cyan : withOpacity(C.blue, 0.85),
          borderColor: C.cyan,
          borderWidth: 1,
        },
        label: {
          show: true,
          position: 'top',
          fontSize: 10,
          color: withOpacity(C.baseContent, 0.75),
          formatter: (p: { data: [number, number, number, number] }) =>
            `${fmtNumber(p.data[2], 0)}万`,
        },
        data: items.map((s) => [s.duration, s.emission / 1000, s.cost / 10000, s.id]),
      },
    ],
  }
})

/** 方案对比：柱=成本（万元），线=碳排（t），tooltip 含工期 */
const compareOption = computed(() => {
  const C = dashBase.value
  const rows = schemeRows.value.slice(0, 5)
  if (rows.length === 0) return {}
  const durationByName = new Map(rows.map((r) => [r.name, r.duration]))
  return {
    backgroundColor: 'transparent',
    grid: { left: 56, right: 52, top: 32, bottom: 26 },
    tooltip: {
      trigger: 'axis',
      backgroundColor: withOpacity(C.surfaceDeep, 0.95),
      borderColor: withOpacity(C.primary, 0.3),
      textStyle: { color: C.baseContent },
      formatter: (params: Array<{ seriesName: string; dataIndex: number; value: number }>) => {
        const name = rows[params[0]?.dataIndex ?? 0]?.name ?? ''
        const lines = params.map((p) => `${p.seriesName}：${fmtNumber(p.value, 1)}`)
        lines.push(`工期：${durationByName.get(name) ?? '—'} 天`)
        return [`<b>${name}</b>`, ...lines].join('<br/>')
      },
    },
    legend: {
      top: 0,
      textStyle: { color: withOpacity(C.baseContent, 0.65), fontSize: legendFontSize.value },
    },
    xAxis: {
      type: 'category' as const,
      data: rows.map((r) => r.name),
      axisLabel: { color: withOpacity(C.baseContent, 0.65) },
      axisLine: { lineStyle: { color: withOpacity(C.label, 0.25) } },
    },
    yAxis: [
      {
        type: 'value' as const,
        name: '万元',
        nameTextStyle: { color: withOpacity(C.baseContent, 0.5) },
        axisLabel: { color: withOpacity(C.baseContent, 0.6) },
        splitLine: { lineStyle: { color: withOpacity(C.label, 0.1) } },
      },
      {
        type: 'value' as const,
        name: 'tCO₂e',
        nameTextStyle: { color: withOpacity(C.baseContent, 0.5) },
        axisLabel: { color: withOpacity(C.baseContent, 0.6) },
        splitLine: { show: false },
      },
    ],
    series: [
      {
        name: '成本',
        type: 'bar' as const,
        barMaxWidth: 26,
        itemStyle: {
          borderRadius: [4, 4, 0, 0],
          color: {
            type: 'linear' as const,
            x: 0,
            y: 0,
            x2: 0,
            y2: 1,
            colorStops: [
              { offset: 0, color: C.cyan },
              { offset: 1, color: C.blue },
            ],
          },
        },
        data: rows.map((r) => Math.round(r.costWan * 10) / 10),
      },
      {
        name: '碳排',
        type: 'line' as const,
        yAxisIndex: 1,
        smooth: true,
        symbolSize: 6,
        lineStyle: { width: 2, color: C.amber },
        itemStyle: { color: C.amber },
        data: rows.map((r) => Math.round(r.emissionT * 10) / 10),
      },
    ],
  }
})

const showcaseChartOption = computed(() => {
  if (chartMode.value === 'gantt') return ganttOption.value
  if (chartMode.value === 'scatter') return scatterOption.value
  return compareOption.value
})

// ─── 物化碳排趋势：计划数据 vs 活动数据（日=曲线；月/年=双堆积柱+双曲线） ───
const embodiedGranularity = ref<'day' | 'month' | 'year'>('month')
const EMBODIED_OPTIONS = [
  { value: 'day', label: '日' },
  { value: 'month', label: '月' },
  { value: 'year', label: '年' },
] as const

type EmbodiedKind = 'actual' | 'planned'
type EmbodiedBucketMap = Map<string, Record<EmbodiedKind, Record<StageSlot, number>>>

function collectEmbodied(
  target: EmbodiedBucketMap,
  items: CarbonUsageStat[],
  kind: EmbodiedKind,
  labelOf: (period: string) => string,
) {
  for (const it of items) {
    const st = usageStageOf(it.resourceName, it.category)
    if (st !== 'production' && st !== 'transport' && st !== 'construction') continue
    const label = labelOf(it.period)
    const entry =
      target.get(label) ??
      ({
        actual: { production: 0, transport: 0, construction: 0 },
        planned: { production: 0, transport: 0, construction: 0 },
      } as Record<EmbodiedKind, Record<StageSlot, number>>)
    entry[kind][st] += it.emission / 1000
    target.set(label, entry)
  }
}

const embodiedSeries = computed(() => {
  const gran = embodiedGranularity.value
  const map: EmbodiedBucketMap = new Map()
  if (gran === 'day') {
    collectEmbodied(map, dayStats.periodItems.value, 'actual', (p) => p.slice(5, 10))
  } else {
    collectEmbodied(map, periodItems.value, 'actual', (p) => p.slice(0, 7))
    collectEmbodied(map, plannedMonthStats.periodItems.value, 'planned', (p) => p.slice(0, 7))
  }
  let labels = Array.from(map.keys()).sort((a, b) => a.localeCompare(b))
  if (gran === 'year') {
    const yearly: EmbodiedBucketMap = new Map()
    for (const label of labels) {
      const entry = map.get(label)!
      const yearLabel = `${label.slice(0, 4)}年`
      const y =
        yearly.get(yearLabel) ??
        ({
          actual: { production: 0, transport: 0, construction: 0 },
          planned: { production: 0, transport: 0, construction: 0 },
        } as Record<EmbodiedKind, Record<StageSlot, number>>)
      for (const kind of ['actual', 'planned'] as EmbodiedKind[]) {
        for (const slot of ['production', 'transport', 'construction'] as StageSlot[]) {
          y[kind][slot] += entry[kind][slot]
        }
      }
      yearly.set(yearLabel, y)
    }
    labels = Array.from(yearly.keys()).sort((a, b) => a.localeCompare(b))
    return labels.map((period) => {
      const v = yearly.get(period)!
      const sum = (k: EmbodiedKind) => v[k].production + v[k].transport + v[k].construction
      return {
        period,
        actual: v.actual,
        planned: v.planned,
        actualTotal: sum('actual'),
        plannedTotal: sum('planned'),
      }
    })
  }
  return labels.map((period) => {
    const v = map.get(period)!
    const sum = (k: EmbodiedKind) => v[k].production + v[k].transport + v[k].construction
    return {
      period,
      actual: v.actual,
      planned: v.planned,
      actualTotal: sum('actual'),
      plannedTotal: sum('planned'),
    }
  })
})

/** 图例显隐状态（点击图例切换选中/取消） */
const hiddenEmbodied = ref<Set<string>>(new Set())
function toggleEmbodiedLegend(label: string) {
  const next = new Set(hiddenEmbodied.value)
  if (next.has(label)) next.delete(label)
  else next.add(label)
  hiddenEmbodied.value = next
}
const isEmbodiedHidden = (label: string) => hiddenEmbodied.value.has(label)

const embodiedOption = computed(() => {
  const C = dashBase.value
  const rows = embodiedSeries.value
  if (rows.length === 0) return {}
  const isDay = embodiedGranularity.value === 'day'
  const hidden = hiddenEmbodied.value
  const stageColor: Record<StageSlot, string> = {
    production: C.cyan,
    transport: C.emerald,
    construction: C.violet,
  }
  const plannedColor: Record<StageSlot, string> = {
    production: withOpacity(stageColorOf('production'), 0.42),
    transport: withOpacity(stageColorOf('transport'), 0.42),
    construction: withOpacity(stageColorOf('construction'), 0.42),
  }
  const vGrad = (top: string, bottom: string) => ({
    type: 'linear' as const,
    x: 0,
    y: 0,
    x2: 0,
    y2: 1,
    colorStops: [
      { offset: 0, color: top },
      { offset: 1, color: bottom },
    ],
  })
  const r2 = (v: number) => Math.round(v * 100) / 100
  const line = (
    name: string,
    data: number[],
    color: string,
    opts: { width?: number; dashed?: boolean; area?: boolean } = {},
  ) => ({
    name,
    type: 'line' as const,
    smooth: true,
    symbol: 'circle',
    symbolSize: 5,
    lineStyle: {
      width: opts.width ?? 2,
      color,
      type: opts.dashed ? ('dashed' as const) : ('solid' as const),
      shadowBlur: 8,
      shadowColor: withOpacity(color, 0.45),
    },
    itemStyle: { color, borderColor: '#fff', borderWidth: 0.5 },
    areaStyle: opts.area
      ? {
          color: vGrad(withOpacity(color, 0.16), withOpacity(color, 0)),
        }
      : undefined,
    data,
  })

  const rawSeries = isDay
    ? [
        {
          key: '活动合计',
          s: line(
            '活动合计',
            rows.map((r) => r2(r.actualTotal)),
            C.amber,
            { width: 2.5, area: true },
          ),
        },
        {
          key: '建材生产',
          s: line(
            '建材生产',
            rows.map((r) => r2(r.actual.production)),
            stageColor.production,
          ),
        },
        {
          key: '建材运输',
          s: line(
            '建材运输',
            rows.map((r) => r2(r.actual.transport)),
            stageColor.transport,
          ),
        },
        {
          key: '建筑建造',
          s: line(
            '建筑建造',
            rows.map((r) => r2(r.actual.construction)),
            stageColor.construction,
          ),
        },
      ]
    : [
        ...STAGE_ORDER.map(({ slot, label }) => ({
          key: label,
          s: {
            name: `计划·${label}`,
            type: 'bar' as const,
            stack: 'planned',
            barMaxWidth: 18,
            itemStyle: {
              color: vGrad(
                withOpacity(plannedColor[slot], 0.55),
                withOpacity(plannedColor[slot], 0.2),
              ),
              borderRadius: [2, 2, 0, 0],
            },
            data: rows.map((r) => r2(r.planned[slot])),
          },
        })),
        ...STAGE_ORDER.map(({ slot, label }) => ({
          key: label,
          s: {
            name: `活动·${label}`,
            type: 'bar' as const,
            stack: 'actual',
            barMaxWidth: 18,
            itemStyle: {
              color: vGrad(stageColor[slot], withOpacity(stageColor[slot], 0.55)),
              shadowBlur: 8,
              shadowColor: withOpacity(stageColor[slot], 0.25),
            },
            data: rows.map((r) => r2(r.actual[slot])),
          },
        })),
        {
          key: '计划合计',
          s: line(
            '计划合计',
            rows.map((r) => r2(r.plannedTotal)),
            C.blue,
            { dashed: true },
          ),
        },
        {
          key: '活动合计',
          s: line(
            '活动合计',
            rows.map((r) => r2(r.actualTotal)),
            C.amber,
            { width: 2.5 },
          ),
        },
      ]

  const series = rawSeries.filter((x) => !hidden.has(x.key)).map((x) => x.s)

  return {
    backgroundColor: 'transparent',
    grid: { left: 52, right: 18, top: 14, bottom: 24 },
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: isDay ? 'line' : 'shadow' },
      backgroundColor: withOpacity(C.surfaceDeep, 0.95),
      borderColor: withOpacity(C.primary, 0.3),
      textStyle: { color: C.baseContent },
      formatter: (params: Array<{ dataIndex: number; marker: string }>) => {
        const row = rows[params[0]?.dataIndex ?? 0]
        if (!row) return ''
        const stageLine = (label: string, s: Record<StageSlot, number>, total: number) =>
          `<b>${label}：${fmtNumber(total, 2)} t</b><br/>` +
          STAGE_ORDER.map(({ slot, label: l }) => `&nbsp;&nbsp;${l} ${fmtNumber(s[slot], 2)}`).join(
            '<br/>',
          )
        return [
          `<div style="margin-bottom:4px;color:#8fb3d4">${row.period}</div>`,
          stageLine('活动数据', row.actual, row.actualTotal),
          !isDay ? '<div style="margin:4px 0;border-top:1px dashed #17426f"></div>' : '',
          !isDay ? stageLine('计划数据', row.planned, row.plannedTotal) : '',
        ].join('')
      },
    },
    legend: { show: false },
    xAxis: {
      type: 'category' as const,
      data: rows.map((r) => r.period),
      axisLine: { lineStyle: { color: withOpacity(C.label, 0.25) } },
      axisLabel: { color: withOpacity(C.baseContent, 0.6), fontSize: 11 },
    },
    yAxis: {
      type: 'value' as const,
      name: 'tCO₂e',
      nameTextStyle: { color: withOpacity(C.baseContent, 0.5) },
      splitLine: { lineStyle: { color: withOpacity(C.label, 0.1) } },
      axisLabel: { color: withOpacity(C.baseContent, 0.6) },
    },
    series,
  }
})

const isEmbodiedEmpty = computed(() => embodiedSeries.value.length === 0)

/** 物化碳排趋势 HTML 图例（与「日/月/年」切换按钮同一行展示） */
const embodiedLegendItems = computed(() => {
  const C = dashBase.value
  const stages = [
    { label: '建材生产', color: C.cyan },
    { label: '建材运输', color: C.emerald },
    { label: '建筑建造', color: C.violet },
  ]
  if (embodiedGranularity.value === 'day') {
    return [
      { label: '活动合计', color: C.amber, kind: 'line' as const },
      ...stages.map((s) => ({ ...s, kind: 'line' as const })),
    ]
  }
  return [
    { label: '计划合计', color: C.blue, kind: 'dashed' as const },
    { label: '活动合计', color: C.amber, kind: 'line' as const },
    ...stages.map((s) => ({ ...s, kind: 'bar' as const })),
  ]
})

// ─── 空间信息（随 项目 → 区块 → 楼栋 下钻联动） ──────────────
const STATUS_TEXT: Record<string, string> = {
  PLANNING: '计划中',
  CONSTRUCTION: '施工中',
  COMPLETED: '已完成',
}
const elapsedDays = computed(() => {
  const start = project.value?.actual_start_date ?? project.value?.planned_start_date
  if (!start) return null
  const days = Math.floor((Date.now() - new Date(start).getTime()) / 86400000)
  return days >= 0 ? days : null
})
const spacePanelTitle = computed(() => {
  if (currentBuilding.value) return '楼栋信息'
  if (currentBlock.value) return '区块信息'
  return '项目信息'
})
const spaceInfoRows = computed<Array<{ label: string; value: string }>>(() => {
  if (currentBuilding.value) {
    const b = currentBuilding.value
    const blk = blocks.value.find((x) => x.id === b.blockId)
    return [
      { label: '楼栋名称', value: b.name },
      { label: '所属区块', value: blk?.name ?? '未关联' },
      {
        label: '建筑面积',
        value: scopeArea.value != null ? `${fmtNumber(scopeArea.value, 0)} m²` : '—',
      },
      {
        label: '地上/地下',
        value: `${b.abovegroundFloors ?? '—'} / ${b.undergroundFloors ?? '—'} 层`,
      },
      { label: '结构形式', value: b.structureType ?? '—' },
      { label: '建筑高度', value: b.buildingHeight != null ? `${b.buildingHeight} m` : '—' },
    ]
  }
  if (currentBlock.value) {
    const b = currentBlock.value
    const bldCount = buildings.value.filter((x) => x.blockId === b.id).length
    const directT =
      scopeItems.value
        .filter((r) => r.scopeType === 'block' && r.blockId === b.id)
        .reduce((s, r) => s + r.emission, 0) / 1000
    return [
      { label: '区块名称', value: b.name },
      { label: '分区编号', value: b.code ?? '—' },
      { label: '负责人', value: b.manager ?? '—' },
      {
        label: '建筑面积',
        value: scopeArea.value != null ? `${fmtNumber(scopeArea.value, 0)} m²` : '—',
      },
      { label: '下辖楼栋', value: `${bldCount} 栋` },
      { label: '直挂工序碳排', value: `${fmtNumber(directT, 2)} t` },
    ]
  }
  return [
    { label: '项目名称', value: project.value?.name ?? '—' },
    { label: '项目状态', value: STATUS_TEXT[project.value?.status ?? ''] ?? '—' },
    { label: '空间结构', value: `${blocks.value.length} 个区块 · ${buildings.value.length} 栋楼` },
    { label: '历时天数', value: elapsedDays.value === null ? '—' : `${elapsedDays.value} 天` },
  ]
})

// ─── 用能碳排趋势：用电 / 用水 / 用油 / 建材 切换 ──────────
type EnergyKind = 'electricity' | 'water' | 'oil' | 'material'
const energyType = ref<EnergyKind>('electricity')
const ENERGY_OPTIONS = [
  { value: 'electricity', label: '用电碳排' },
  { value: 'water', label: '用水碳排' },
  { value: 'oil', label: '用油碳排' },
  { value: 'material', label: '建材碳排' },
] as const

/** 用能匹配：后端 bucket 为 water / electricity 英文标记；用油及未指定桶的用能按资源名关键字兜底 */
function matchesEnergy(
  it: { resourceName: string; category: ResourceCategory; bucket?: string | null },
  kind: EnergyKind,
): boolean {
  if (kind === 'material') return it.category === 'material'
  if (kind === 'electricity') return it.bucket === 'electricity' || /电/.test(it.resourceName)
  if (kind === 'water') return it.bucket === 'water' || /水/.test(it.resourceName)
  return it.bucket === 'oil' || /油/.test(it.resourceName)
}

/** 月度某类用能/建材碳排（t） */
const energySeries = computed(() => {
  const mode = energyType.value
  const byPeriod = new Map<string, number>()
  for (const it of periodItems.value) {
    if (!matchesEnergy(it, mode)) continue
    const label = it.period.slice(0, 7)
    byPeriod.set(label, (byPeriod.get(label) ?? 0) + it.emission)
  }
  return Array.from(byPeriod.entries())
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([period, kg]) => ({ period, t: kg / 1000 }))
})

const energyOption = computed(() => {
  const C = dashBase.value
  const rows = energySeries.value
  if (rows.length === 0) return {}
  const name = ENERGY_OPTIONS.find((o) => o.value === energyType.value)?.label ?? ''
  return {
    backgroundColor: 'transparent',
    grid: { left: 52, right: 18, top: 30, bottom: 26 },
    tooltip: {
      trigger: 'axis',
      backgroundColor: withOpacity(C.surfaceDeep, 0.95),
      borderColor: withOpacity(C.primary, 0.3),
      textStyle: { color: C.baseContent },
      valueFormatter: (v: number) => `${fmtNumber(v, 2)} t`,
    },
    xAxis: {
      type: 'category' as const,
      data: rows.map((r) => r.period),
      axisLine: { lineStyle: { color: withOpacity(C.label, 0.25) } },
      axisLabel: { color: withOpacity(C.baseContent, 0.6) },
    },
    yAxis: {
      type: 'value' as const,
      name: 'tCO₂e',
      nameTextStyle: { color: withOpacity(C.baseContent, 0.5) },
      splitLine: { lineStyle: { color: withOpacity(C.label, 0.1) } },
      axisLabel: { color: withOpacity(C.baseContent, 0.6) },
    },
    series: [
      {
        name,
        type: 'line' as const,
        smooth: true,
        symbolSize: 5,
        lineStyle: { width: 2, color: C.cyan },
        itemStyle: { color: C.cyan },
        areaStyle: {
          color: {
            type: 'linear' as const,
            x: 0,
            y: 0,
            x2: 0,
            y2: 1,
            colorStops: [
              { offset: 0, color: withOpacity(C.cyan, 0.25) },
              { offset: 1, color: withOpacity(C.cyan, 0) },
            ],
          },
        },
        data: rows.map((r) => Math.round(r.t * 100) / 100),
      },
    ],
  }
})

// ─── 重点用能分布：与用能碳排趋势同口径（periodItems 统一聚合） ───
const energyStat = (kind: EnergyKind) => {
  const kg = periodItems.value
    .filter((it) => matchesEnergy(it, kind))
    .reduce((s, it) => s + it.emission, 0)
  return kg / 1000
}
const energyCards = computed(() => [
  { label: '用电碳排', valueT: energyStat('electricity'), icon: 'bolt' },
  { label: '用水碳排', valueT: energyStat('water'), icon: 'water_drop' },
  { label: '用油碳排', valueT: energyStat('oil'), icon: 'oil_barrel' },
])

const machineryRank = computed(() => {
  const total = totalEmissionTon.value
  return byResource.value
    .filter((r) => r.category === 'machinery')
    .sort((a, b) => b.emissionKg - a.emissionKg)
    .slice(0, 5)
    .map((r) => ({
      name: r.resourceName,
      valueT: r.emissionKg / 1000,
      pct: total > 0 ? Math.round((r.emissionKg / 1000 / total) * 100) : 0,
    }))
})
</script>

<template>
  <div class="dash">
    <!-- 顶部标题栏：左侧 天气+时间点 | 居中标题 | 右侧 项目切换 / 返回平台 / 时间 -->
    <header class="dash-top">
      <div class="dash-top-side left">
        <span class="dash-weather">
          <span class="material-symbols-outlined icon-sm text-cyan">partly_cloudy_day</span>
          {{ weatherText }}
        </span>
        <select v-model="blockSelectValue" class="dash-select space" aria-label="选择区块">
          <option value="">全部区块</option>
          <option v-for="b in blocks" :key="b.id" :value="String(b.id)">{{ b.name }}</option>
        </select>
        <select
          :value="buildingSelectValue"
          class="dash-select space"
          :disabled="spaceScope.level === 'project'"
          aria-label="选择楼栋"
          @change="onBuildingSelectChange"
        >
          <option value="">全部楼栋</option>
          <option v-for="b in buildingOptions" :key="b.id" :value="String(b.id)">
            {{ b.name }}
          </option>
        </select>
        <button
          v-if="spaceScope.level !== 'project'"
          type="button"
          class="dash-back space"
          @click="drillUp"
        >
          <span class="material-symbols-outlined icon-sm">undo</span>
          返回上级
        </button>
      </div>
      <div class="dash-head">
        <h1 class="dash-title">
          <span class="wing wing-left" aria-hidden="true" />
          施工碳排放多目标优化数据看板
          <span class="wing wing-right" aria-hidden="true" />
        </h1>
      </div>
      <div class="dash-top-side right">
        <select
          class="dash-select"
          :value="currentProjectIdStr"
          aria-label="切换项目"
          @change="switchProject(($event.target as HTMLSelectElement).value)"
        >
          <option v-for="opt in projectOptions" :key="opt.value" :value="opt.value">
            {{ opt.label }}
          </option>
        </select>
        <button type="button" class="dash-back" @click="goBack">
          <span class="material-symbols-outlined icon-sm">arrow_back</span>
          返回平台
        </button>
        <span class="dash-weather dash-datetime">{{ dateText }}</span>
      </div>
    </header>

    <!-- 三栏网格：
         左列：当前空间信息（项目/区块/楼栋） → 碳排放构成 → 累计碳排放
         中栏：六指标长条 + 空间看图/优化图表（跨一二行），底行为物化碳排趋势
         右列：项目横向对比 → 用能碳排趋势 → 重点用能分布 -->
    <div class="dash-cols">
      <!-- 左一：当前空间信息 -->
      <section class="dash-panel area-info flex flex-col">
        <h2 class="pt">
          <span class="pt-text">{{ spacePanelTitle }}</span>
        </h2>
        <div class="info-rows">
          <div v-for="row in spaceInfoRows" :key="row.label" class="info-row">
            <span class="ik">{{ row.label }}</span>
            <span
              class="iv truncate"
              :class="{ 'status-tag': row.label === '项目状态' }"
              :title="row.value"
            >
              {{ row.value }}
            </span>
          </div>
        </div>
      </section>

      <!-- 中栏（跨第一二行）：单卡片 = 标题「项目综合展示」+ 六指标 + 项目图片/优化图表 -->
      <section class="dash-panel area-mid flex flex-col">
        <h2 class="pt"><span class="pt-text">项目综合展示</span></h2>
        <div class="metric-strip-inline">
          <div v-for="k in kpis" :key="k.label" class="metric">
            <div class="flex items-center gap-1.5">
              <span class="material-symbols-outlined icon-sm text-cyan">{{ k.icon }}</span>
              <span class="mk">{{ k.label }}</span>
            </div>
            <div class="mv" :style="{ color: k.color, textShadow: `0 0 10px ${k.color}66` }">
              {{ k.value }}<small v-if="k.unit"> {{ k.unit }}</small>
            </div>
          </div>
        </div>

        <div class="showcase-frame">
          <VChart
            v-if="showcaseMode === 'chart'"
            :option="showcaseChartOption"
            autoresize
            class="w-full h-full"
          />
          <VChart
            v-else-if="spaceScope.level === 'building'"
            :option="buildingLimitOption"
            autoresize
            class="w-full h-full"
          />
          <template v-else>
            <img
              v-if="projectImage"
              :src="projectImage"
              :alt="`${project?.name ?? ''} 项目图片`"
              class="absolute inset-0 h-full w-full object-cover"
            />
            <div
              v-else
              class="absolute inset-0 flex items-center justify-center text-sm"
              style="color: #8fb3d4; opacity: 0.7"
            >
              请到「项目信息」页上传项目图片
            </div>
          </template>

          <!-- 画面内右上角悬浮切换：项目图片 / 优化图表 -->
          <div class="showcase-overlay">
            <select
              v-if="showcaseMode === 'chart'"
              v-model="chartMode"
              class="chart-select"
              aria-label="切换图表"
            >
              <option v-for="o in CHART_OPTIONS" :key="o.value" :value="o.value">
                {{ o.label }}
              </option>
            </select>
            <button
              type="button"
              class="mode-toggle-btn"
              :title="showcaseMode === 'space' ? '切换到优化图表' : '切换到项目图片'"
              :aria-label="showcaseMode === 'space' ? '切换到优化图表' : '切换到项目图片'"
              @click="showcaseMode = showcaseMode === 'space' ? 'chart' : 'space'"
            >
              <span class="material-symbols-outlined icon-xs">
                {{ showcaseMode === 'space' ? 'bar_chart' : 'image' }}
              </span>
              {{ showcaseMode === 'space' ? '优化图表' : '项目图片' }}
            </button>
          </div>
        </div>
      </section>

      <!-- 右一：用能碳排趋势 -->
      <section class="dash-panel area-trend flex flex-col">
        <h2 class="pt"><span class="pt-text">用能碳排趋势</span></h2>
        <div class="pt-tools">
          <SegmentControl
            v-model="energyType"
            :options="[...ENERGY_OPTIONS]"
            size="sm"
            aria-label="切换用能类型"
          />
        </div>
        <div v-if="energySeries.length > 0" class="chart-box">
          <VChart :option="energyOption" autoresize class="w-full h-full" />
        </div>
        <p v-else class="empty-tip">暂无数据</p>
      </section>

      <!-- 左二：碳排放构成（阶段 / 空间 / 资源） -->
      <section class="dash-panel area-composition flex flex-col">
        <h2 class="pt"><span class="pt-text">碳排放构成</span></h2>
        <div class="pt-tools">
          <SegmentControl
            v-model="compositionMode"
            :options="[...COMPOSITION_OPTIONS]"
            size="sm"
            aria-label="切换构成维度"
          />
        </div>
        <div v-if="compositionData.some((i) => i.kg > 0)" class="chart-box">
          <VChart :option="compositionOption" autoresize class="w-full h-full" />
        </div>
        <p v-else class="empty-tip">暂无数据</p>
      </section>

      <!-- 右二：重点用能分布 -->
      <section class="dash-panel area-distribution flex flex-col">
        <h2 class="pt"><span class="pt-text">重点用能分布</span></h2>
        <div class="energy-cards">
          <div v-for="e in energyCards" :key="e.label" class="energy-card">
            <span class="material-symbols-outlined icon-sm text-cyan">{{ e.icon }}</span>
            <div>
              <div class="ek">{{ e.label }}</div>
              <div class="ev">{{ fmtNumber(e.valueT, 1) }}<small> t</small></div>
            </div>
          </div>
        </div>
        <div class="rank-head">机械碳排排名</div>
        <div v-if="machineryRank.length > 0" class="rank">
          <div v-for="(r, i) in machineryRank" :key="r.name" class="rank-row">
            <span class="rank-no" :class="{ hot: i < 3 }">{{ i + 1 }}</span>
            <span class="rank-name truncate">{{ r.name }}</span>
            <span class="rank-bar"><i :style="{ width: `${Math.max(r.pct, 2)}%` }" /></span>
            <span class="rank-val">{{ fmtNumber(r.valueT, 1) }} t</span>
          </div>
        </div>
        <p v-else class="empty-tip">暂无机械碳排数据</p>
      </section>

      <!-- 左三：累计碳排放 -->
      <section class="dash-panel area-summary flex flex-col">
        <h2 class="pt"><span class="pt-text">累计碳排放</span></h2>
        <div class="flex items-baseline gap-2 flex-wrap">
          <span class="num-big">{{ fmtNumber(totalEmissionTon, 1) }}</span>
          <span class="num-unit">tCO₂e</span>
          <span v-if="emissionLimit !== null" class="tag-limit" :class="overLimit ? 'over' : 'ok'">
            {{ overLimit ? '超标' : '不超标' }}
          </span>
        </div>
        <div v-if="emissionLimit !== null" class="limit-line">
          碳排指标 {{ fmtNumber(emissionLimit, 1) }} tCO₂e
        </div>
        <div class="flex-1 flex flex-col justify-evenly mt-1">
          <div v-for="(row, i) in stageRows" :key="row.name" class="stage-row">
            <div class="flex items-center gap-2">
              <span
                class="stage-no"
                :style="
                  i === 0
                    ? {
                        background: `linear-gradient(135deg, ${row.color}, ${row.color}99)`,
                        color: '#04101f',
                      }
                    : undefined
                "
              >
                {{ i + 1 }}
              </span>
              <span class="stage-name">{{ row.name }}</span>
              <span class="stage-val">{{ fmtNumber(row.valueT, 1) }} t</span>
              <span class="stage-pct">{{ row.pct }}%</span>
            </div>
            <div class="stage-bar">
              <i
                :style="{
                  width: `${Math.max(row.pct, 2)}%`,
                  background: `linear-gradient(90deg, ${row.color}88, ${row.color})`,
                  boxShadow: `0 0 8px ${row.color}55`,
                }"
              />
            </div>
          </div>
        </div>
      </section>

      <!-- 中三：物化碳排趋势（图例与「日/月/年」同一行） -->
      <section class="dash-panel area-embodied flex flex-col">
        <h2 class="pt"><span class="pt-text">物化碳排趋势</span></h2>
        <div class="embodied-toolbar">
          <div class="embodied-legend" aria-label="图例（点击切换显隐）">
            <button
              v-for="item in embodiedLegendItems"
              :key="item.label"
              type="button"
              class="legend-item"
              :class="{ off: isEmbodiedHidden(item.label) }"
              :aria-pressed="!isEmbodiedHidden(item.label)"
              :title="
                isEmbodiedHidden(item.label) ? `点击显示 ${item.label}` : `点击隐藏 ${item.label}`
              "
              @click="toggleEmbodiedLegend(item.label)"
            >
              <i
                class="legend-swatch"
                :class="item.kind"
                :style="
                  isEmbodiedHidden(item.label)
                    ? undefined
                    : item.kind === 'dashed'
                      ? { borderTopColor: item.color }
                      : { background: item.color, boxShadow: `0 0 6px ${item.color}` }
                "
              />
              {{ item.label }}
            </button>
          </div>
          <SegmentControl
            v-model="embodiedGranularity"
            :options="[...EMBODIED_OPTIONS]"
            size="sm"
            aria-label="切换粒度"
          />
        </div>
        <div v-if="!isEmbodiedEmpty" class="chart-box">
          <VChart :option="embodiedOption" autoresize class="w-full h-full" />
        </div>
        <p v-else class="empty-tip">暂无数据</p>
      </section>

      <!-- 右三：项目横向对比（工期 / 成本 / 碳排放 雷达图） -->
      <section class="dash-panel area-compare flex flex-col">
        <h2 class="pt">
          <span class="pt-text">项目横向对比</span>
          <button
            type="button"
            class="expand-btn"
            title="展开项目横向对比"
            aria-label="展开项目横向对比"
            @click="showCompareModal = true"
          >
            <span class="material-symbols-outlined icon-sm">open_in_full</span>
          </button>
        </h2>
        <div v-if="currentCompareRow" class="compare-metrics">
          <div class="cm-item">
            <span class="cm-k">工期</span>
            <span class="cm-v"
              >{{ fmtNumber(currentCompareRow.durationDays, 0) }}<small> 天</small></span
            >
          </div>
          <div class="cm-item">
            <span class="cm-k">成本</span>
            <span class="cm-v"
              >{{ fmtNumber(currentCompareRow.costWan, 0) }}<small> 万</small></span
            >
          </div>
          <div class="cm-item">
            <span class="cm-k">碳排放</span>
            <span class="cm-v"
              >{{ fmtNumber(currentCompareRow.emissionT, 1) }}<small> t</small></span
            >
          </div>
        </div>
        <div v-if="compareRows.length > 0" class="chart-box">
          <VChart :option="compareRadarOption" autoresize class="w-full h-full" />
        </div>
        <p v-else class="empty-tip">
          {{ compareQuery.asyncStatus.value === 'loading' ? '加载中…' : '暂无项目对比数据' }}
        </p>
      </section>

      <!-- 项目横向对比展开弹窗：大雷达图 + 明细表 -->
      <BaseModal
        v-model:open="showCompareModal"
        title="项目横向对比"
        class="max-w-4xl compare-modal"
      >
        <div class="compare-modal-chart">
          <VChart
            v-if="compareRows.length > 0"
            :option="compareRadarExpandedOption"
            autoresize
            class="w-full h-full"
          />
        </div>
        <div v-if="compareRows.length > 0" class="overflow-x-auto px-1 mt-3">
          <table class="table">
            <thead>
              <tr>
                <th class="text-left">项目名称</th>
                <th class="text-center">工期（天）</th>
                <th class="text-center">成本（万元）</th>
                <th class="text-center">碳排放（tCO₂e）</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in compareRows" :key="r.projectId">
                <td class="text-left font-medium">
                  {{ r.name }}
                  <span
                    v-if="r.projectId === currentProjectId"
                    class="badge badge-primary badge-sm ml-1"
                    >当前</span
                  >
                </td>
                <td class="text-center font-num">{{ fmtNumber(r.durationDays, 0) }}</td>
                <td class="text-center font-num">{{ fmtNumber(r.costWan, 1) }}</td>
                <td class="text-center font-num">{{ fmtNumber(r.emissionT, 1) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </BaseModal>
    </div>
  </div>
</template>

<style scoped>
/* ── 设计令牌：背景 #050E1F · 卡片半透明深蓝 · 边框 #17426F
 * 主文字 #D8E9F8 · 次级 #8FB3D4 · 强调 #2EE6FF · 成功 #36E39A · 提醒 #FFC53D */
.dash {
  position: relative;
  height: 100vh;
  display: flex;
  flex-direction: column;
  padding: 0.75rem 1rem 1rem;
  background:
    radial-gradient(1100px 420px at 50% -10%, rgb(46 230 255 / 0.14), transparent 60%),
    radial-gradient(700px 380px at 8% 100%, rgb(37 99 235 / 0.12), transparent 65%),
    radial-gradient(700px 380px at 95% 90%, rgb(129 140 248 / 0.08), transparent 65%), #040b1a;
  color: #e2f0ff;
  overflow: hidden;
}

/* ── 顶部标题栏 ── */
.dash-top {
  display: grid;
  grid-template-columns: 1fr auto 1fr;
  align-items: center;
  gap: 1rem;
  padding: 2px 0 12px;
  flex-shrink: 0;
}
.dash-top-side {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}
.dash-top-side.right {
  justify-content: flex-end;
}
.dash-top-side.left {
  flex-wrap: wrap;
  row-gap: 4px;
}
.dash-time {
  font-size: 13px;
  color: #8fb3d4;
  letter-spacing: 0.04em;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.dash-weather {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  color: #d8e9f8;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
.dash-datetime {
  color: #d8e9f8;
}
.dash-clock {
  color: #2ee6ff;
  font-weight: 600;
}
.dash-head {
  text-align: center;
}
.dash-title {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 18px;
  font-size: 25px;
  font-weight: 700;
  letter-spacing: 0.08em;
  color: #fff;
  background: linear-gradient(180deg, #ffffff, #8fb3ff);
  -webkit-background-clip: text;
  background-clip: text;
  -webkit-text-fill-color: transparent;
  white-space: nowrap;
}
.wing {
  width: 110px;
  height: 14px;
  flex-shrink: 0;
  background:
    linear-gradient(90deg, transparent, rgb(46 230 255 / 0.75)) left center / 100% 1px no-repeat,
    linear-gradient(90deg, transparent, rgb(46 230 255 / 0.35)) left 5px / 72% 1px no-repeat;
}
.wing-right {
  transform: scaleX(-1);
}
.dash-select,
.dash-back {
  width: 132px;
  height: 30px;
  flex-shrink: 0;
  border-radius: 8px;
  background: rgb(12 34 64 / 0.85);
  border: 1px solid #17426f;
  color: #d8e9f8;
  font-size: 12.5px;
  white-space: nowrap;
}
.dash-select {
  padding: 0 8px;
  outline: none;
  text-overflow: ellipsis;
}
.dash-back {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  cursor: pointer;
}
.dash-back:hover {
  border-color: #2ee6ff;
  color: #ffffff;
}

/* ── 顶栏空间下钻控件（与项目切换同高 30px） ── */
.dash-select.space,
.dash-back.space {
  width: 104px;
  height: 30px;
  font-size: 12px;
  border-color: #1d5a8c;
}
.dash-select.space:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
.dash-back.space {
  border-color: rgb(46 230 255 / 0.45);
  color: #2ee6ff;
}
/* ── 物化碳排趋势：图例与「日/月/年」同行 ── */
.embodied-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 6px;
  flex-shrink: 0;
}
.embodied-legend {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.legend-item {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 1px 4px;
  border: none;
  border-radius: 4px;
  background: transparent;
  font-size: 11px;
  color: #c4def5;
  white-space: nowrap;
  cursor: pointer;
  transition:
    opacity 0.15s,
    color 0.15s;
}
.legend-item:hover {
  color: #fff;
  background: rgb(46 230 255 / 0.08);
}
.legend-item.off {
  opacity: 0.35;
}
.legend-item.off .legend-swatch {
  background: #8fb3d4 !important;
  border-top-color: #8fb3d4 !important;
  box-shadow: none !important;
}
.legend-swatch {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 2px;
  flex-shrink: 0;
}
.legend-swatch.line {
  height: 2px;
  width: 12px;
  border-radius: 1px;
}
.legend-swatch.dashed {
  height: 0;
  width: 12px;
  background: transparent;
  border-top: 2px dashed;
}

/* ── 看板内分段切换按钮：深色玻璃槽 + 科技蓝发光选中态 ── */
.dash :deep(.segment-control) {
  background: transparent;
  border: none;
  box-shadow: none;
  padding: 0;
}
.dash :deep(.segment-btn) {
  color: #9cc3e5;
}
.dash :deep(.segment-btn:hover:not(:disabled)) {
  color: #e6f5ff;
  background: rgb(46 230 255 / 0.08);
}
.dash :deep(.segment-btn[aria-selected='true']),
.dash :deep(.segment-btn[aria-checked='true']) {
  background: linear-gradient(135deg, rgb(34 211 238 / 0.28), rgb(37 99 235 / 0.42));
  color: #ffffff;
  box-shadow:
    0 0 10px rgb(46 230 255 / 0.28),
    inset 0 0 0 1px rgb(46 230 255 / 0.55);
  text-shadow: 0 0 6px rgb(46 230 255 / 0.5);
}

.tool-tip {
  margin-right: auto;
  font-size: 11px;
  color: #8fb3d4;
  align-self: center;
}
.limit-line {
  font-size: 11px;
  color: #8fb3d4;
  margin-top: 2px;
}

/* ── 三栏网格（各行跨栏对齐）
 * 左列：当前空间信息 / 碳排放构成 / 累计碳排放
 * 中栏：跨第一、二行的指标长条 + 空间看图/优化图表，底行为物化碳排趋势
 * 右列：项目横向对比 / 用能碳排趋势 / 重点用能分布 */
.dash-cols {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: 340px minmax(0, 1fr) 380px;
  grid-template-rows: 1.1fr 1.3fr 1fr;
  grid-template-areas:
    'info mid compare'
    'composition mid trend'
    'summary embodied distribution';
  gap: 10px;
}
.area-compare {
  grid-area: compare;
}
.area-mid {
  grid-area: mid;
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
  min-height: 0;
}
.area-summary {
  grid-area: summary;
}
.area-info {
  grid-area: info;
}
.area-composition {
  grid-area: composition;
}
.area-trend {
  grid-area: trend;
}
.area-scheme {
  grid-area: scheme;
}
.area-embodied {
  grid-area: embodied;
}
.area-distribution {
  grid-area: distribution;
}
@media (max-width: 1280px) {
  .dash {
    height: auto;
    overflow: visible;
  }
  .dash-cols {
    grid-template-columns: 1fr;
    grid-template-rows: none;
    grid-template-areas:
      'mid'
      'info'
      'compare'
      'summary'
      'composition'
      'embodied'
      'trend'
      'distribution';
  }
  .wing {
    display: none;
  }
  .showcase-frame {
    min-height: 260px;
  }
}

/* ── 卡片：高透玻璃拟态 + 科技蓝描边与内发光 ── */
.dash-panel,
.metric-strip {
  position: relative;
  background: linear-gradient(180deg, rgb(14 38 72 / 0.36), rgb(8 22 44 / 0.44));
  backdrop-filter: blur(10px) saturate(1.2);
  border: 1px solid rgb(46 230 255 / 0.22);
  box-shadow:
    inset 0 0 24px rgb(46 230 255 / 0.035),
    0 6px 20px rgb(0 0 0 / 0.28);
  border-radius: 10px;
  padding: 12px 14px;
  min-width: 0;
}
.dash-panel::before,
.dash-panel::after,
.metric-strip::before,
.metric-strip::after {
  content: '';
  position: absolute;
  width: 14px;
  height: 14px;
  pointer-events: none;
}
.dash-panel::before,
.metric-strip::before {
  top: -1px;
  left: -1px;
  border-top: 2px solid #2ee6ff;
  border-left: 2px solid #2ee6ff;
  border-top-left-radius: 10px;
}
.dash-panel::after,
.metric-strip::after {
  bottom: -1px;
  right: -1px;
  border-bottom: 2px solid #2ee6ff;
  border-right: 2px solid #2ee6ff;
  border-bottom-right-radius: 10px;
}

.pt {
  font-size: 15px;
  font-weight: 600;
  color: #d8e9f8;
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
  flex-shrink: 0;
}
/* 标题样式（设计稿标题条）：渐变竖条 + 右侧拖尾光线 */
.pt-text {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  letter-spacing: 0.04em;
}
.pt-text::before {
  content: '';
  width: 4px;
  height: 15px;
  border-radius: 2px;
  background: linear-gradient(180deg, #2ee6ff, #2563eb);
}
.pt-text::after {
  content: '';
  width: 48px;
  height: 1px;
  background: linear-gradient(90deg, rgb(46 230 255 / 0.8), transparent);
}
/* 卡片内工具条：标题下方单独一行，右对齐 */
.pt-tools {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-bottom: 8px;
  flex-shrink: 0;
}
/* 图表切换下拉选（深色大屏风格，与 .dash-select 同族、高度贴合分段控件 sm） */
.chart-select {
  height: 26px;
  padding: 0 8px;
  border-radius: 6px;
  background: rgb(12 34 64 / 0.85);
  border: 1px solid #17426f;
  color: #d8e9f8;
  font-size: 12px;
  outline: none;
  cursor: pointer;
}
.chart-select:hover,
.chart-select:focus {
  border-color: #2ee6ff;
}
.chart-box {
  flex: 1;
  min-height: 120px;
}
.empty-tip {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  color: #8fb3d4;
  opacity: 0.7;
  font-size: 13px;
}
.text-cyan {
  color: #2ee6ff;
}
.text-faint {
  color: #8fb3d4;
  opacity: 0.7;
}

/* ── 六指标行（内嵌于项目综合展示卡片顶部，无外框） ── */
.metric-strip-inline {
  display: grid;
  grid-template-columns: repeat(6, 1fr);
  height: 74px;
  flex-shrink: 0;
  margin-bottom: 10px;
}
.metric {
  padding: 0 14px;
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 4px;
  min-width: 0;
}
@media (max-width: 900px) {
  .metric-strip-inline {
    grid-template-columns: repeat(3, 1fr);
    height: auto;
    min-height: 74px;
  }
  .metric {
    padding: 10px 14px;
  }
}
.mk {
  font-size: 13px;
  color: #8fb3d4;
  white-space: nowrap;
}
.mv {
  font-size: 24px;
  font-weight: 700;
  color: #ffffff;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.mv small {
  font-size: 12px;
  font-weight: 500;
  color: #8fb3d4;
  text-shadow: none;
}

/* ── 项目综合展示（填充中栏剩余高度，顶部即六指标长条下方） ── */
.area-showcase {
  flex: 1;
  min-height: 0;
}
.mode-toggle-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: 26px;
  padding: 0 9px;
  border-radius: 6px;
  border: 1px solid rgb(46 230 255 / 0.4);
  background: linear-gradient(135deg, rgb(34 211 238 / 0.2), rgb(37 99 235 / 0.3));
  color: #e6f7ff;
  font-size: 11.5px;
  white-space: nowrap;
  cursor: pointer;
  transition:
    box-shadow 0.15s,
    border-color 0.15s;
}
.mode-toggle-btn:hover {
  border-color: #2ee6ff;
  box-shadow: 0 0 8px rgb(46 230 255 / 0.3);
}

.showcase-overlay {
  position: absolute;
  top: 8px;
  right: 8px;
  z-index: 5;
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 2px;
  border-radius: 8px;
  background: rgb(5 14 31 / 0.72);
  border: 1px solid rgb(23 66 111 / 0.7);
  backdrop-filter: blur(4px);
}
.showcase-frame {
  position: relative;
  flex: 1;
  min-height: 260px;
  border-radius: 8px;
  border: 1px solid #17426f;
  overflow: hidden;
  background: rgb(10 27 51 / 0.6);
}

/* ── 累计碳排放 ── */
.num-big {
  font-size: 30px;
  font-weight: 700;
  color: #ffffff;
  font-variant-numeric: tabular-nums;
}
.num-unit {
  font-size: 14px;
  color: #8fb3d4;
}
.tag-limit {
  font-size: 12px;
  padding: 1px 8px;
  border-radius: 10px;
  margin-left: auto;
}
.tag-limit.ok {
  color: #36e39a;
  background: rgb(54 227 154 / 0.12);
}
.tag-limit.over {
  color: #ff7a7a;
  background: rgb(245 108 108 / 0.14);
}
.stage-row {
  padding: 5px 0;
}
.stage-row + .stage-row {
  border-top: 1px dashed rgb(23 66 111 / 0.8);
}
.stage-no {
  width: 18px;
  height: 18px;
  border-radius: 5px;
  background: rgb(255 255 255 / 0.08);
  color: #8fb3d4;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 11px;
  flex-shrink: 0;
}
.stage-no.hot {
  background: linear-gradient(135deg, #2ee6ff, #2563eb);
  color: #fff;
}
.stage-name {
  font-size: 15px;
  color: #d8e9f8;
}
.stage-val {
  font-size: 19px;
  font-weight: 600;
  color: #ffffff;
  margin-left: auto;
  font-variant-numeric: tabular-nums;
}
.stage-pct {
  font-size: 13px;
  color: #8fb3d4;
  width: 40px;
  text-align: right;
  font-variant-numeric: tabular-nums;
}
.stage-bar {
  margin-top: 6px;
  height: 9px;
  border-radius: 5px;
  background: rgb(255 255 255 / 0.07);
  overflow: hidden;
}
.stage-bar i {
  display: block;
  height: 100%;
  border-radius: 5px;
  background: linear-gradient(90deg, #2ee6ff, #2563eb);
}

.expand-btn {
  margin-left: auto;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  border: none;
  border-radius: 5px;
  background: transparent;
  color: #8fb3d4;
  cursor: pointer;
  transition:
    color 0.15s,
    background 0.15s;
}
.expand-btn:hover {
  color: #2ee6ff;
  background: rgb(46 230 255 / 0.1);
}
.compare-modal-chart {
  height: 380px;
  width: 100%;
}

/* 展开弹窗：大屏深蓝玻璃配色 + 高对比可读文字 */
:deep(.compare-modal) {
  background: linear-gradient(180deg, rgb(14 38 72 / 0.96), rgb(8 22 44 / 0.97));
  border: 1px solid rgb(46 230 255 / 0.28);
  box-shadow:
    0 12px 40px rgb(0 0 0 / 0.55),
    inset 0 0 24px rgb(46 230 255 / 0.04);
  backdrop-filter: blur(12px);
  color: #e2f0ff;
}
:deep(.compare-modal h3) {
  color: #f0f8ff;
  font-size: 15px;
  text-shadow: 0 0 8px rgb(46 230 255 / 0.25);
}
:deep(.compare-modal .btn-icon) {
  color: #9cc3e5;
  background: rgb(12 34 64 / 0.6);
  border-color: rgb(46 230 255 / 0.22);
}
:deep(.compare-modal .btn-icon:hover) {
  color: #2ee6ff;
  border-color: #2ee6ff;
}
:deep(.compare-modal .table) {
  color: #e2f0ff;
}
:deep(.compare-modal .table thead tr) {
  background: linear-gradient(90deg, rgb(37 99 235 / 0.5), rgb(34 211 238 / 0.28));
}
:deep(.compare-modal .table thead th) {
  color: #d8f3ff;
  font-weight: 600;
  border-bottom: 1px solid rgb(46 230 255 / 0.25);
}
:deep(.compare-modal .table tbody tr:nth-child(odd)) {
  background: rgb(12 34 64 / 0.35);
}
:deep(.compare-modal .table tbody tr:nth-child(even)) {
  background: rgb(46 230 255 / 0.05);
}
:deep(.compare-modal .table tbody tr) {
  border-bottom: 1px solid rgb(46 230 255 / 0.08);
}
:deep(.compare-modal .table tbody td) {
  color: #dcecff;
}
:deep(.compare-modal .table tbody td.font-num) {
  color: #8fd8ff;
}
:deep(.compare-modal .badge-primary) {
  background: rgb(46 230 255 / 0.18);
  color: #5eeaff;
  border: 1px solid rgb(46 230 255 / 0.35);
}

/* ── 项目横向对比（当前项目三指标无边框 + 多项目雷达图） ── */
.compare-metrics {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 4px;
  margin-bottom: 2px;
  flex-shrink: 0;
}
.cm-item {
  display: flex;
  flex-direction: column;
  gap: 1px;
  padding: 2px 0;
  border: none;
  background: transparent;
}
.cm-k {
  font-size: 11px;
  color: #8fb3d4;
}
.cm-v {
  font-size: 15px;
  font-weight: 700;
  color: #2ee6ff;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.cm-v small {
  font-size: 10px;
  font-weight: 400;
  color: #8fb3d4;
}

/* ── 项目信息（施工中青色 / 历时金色） ── */
.info-rows {
  display: flex;
  flex-direction: column;
  gap: 7px;
  padding: 2px;
}
.info-row {
  display: flex;
  align-items: baseline;
  gap: 12px;
}
.ik {
  font-size: 13.5px;
  color: #8fb3d4;
  flex-shrink: 0;
}
.iv {
  font-size: 14.5px;
  color: #d8e9f8;
  min-width: 0;
}
.status-tag {
  color: #2ee6ff;
  font-weight: 600;
}
.iv.days {
  font-size: 20px;
  font-weight: 700;
  color: #ffc53d;
  font-variant-numeric: tabular-nums;
}
.iv.days small {
  font-size: 13px;
  font-weight: 500;
  color: #8fb3d4;
}

/* ── 用能分布 ── */
.energy-cards {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 8px;
  margin-bottom: 10px;
  flex-shrink: 0;
}
.energy-card {
  display: flex;
  align-items: center;
  gap: 8px;
  background: rgb(255 255 255 / 0.04);
  border: 1px solid #17426f;
  border-radius: 8px;
  padding: 8px 10px;
}
.ek {
  font-size: 11px;
  color: #8fb3d4;
}
.ev {
  font-size: 17px;
  font-weight: 600;
  color: #ffffff;
  font-variant-numeric: tabular-nums;
}
.ev small {
  font-size: 11px;
  font-weight: 500;
  color: #8fb3d4;
}
.rank-head {
  font-size: 13px;
  color: #8fb3d4;
  margin-bottom: 4px;
  flex-shrink: 0;
}
.rank {
  flex: 1;
  display: flex;
  flex-direction: column;
  justify-content: space-evenly;
}
.rank-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 4px 2px;
}
.rank-no {
  width: 18px;
  height: 18px;
  border-radius: 5px;
  background: rgb(255 255 255 / 0.08);
  color: #8fb3d4;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 11px;
  flex-shrink: 0;
}
.rank-no.hot {
  background: linear-gradient(135deg, #2ee6ff, #2563eb);
  color: #fff;
}
.rank-name {
  font-size: 13px;
  color: #d8e9f8;
  width: 110px;
  flex-shrink: 0;
}
.rank-bar {
  flex: 1;
  height: 8px;
  border-radius: 4px;
  background: rgb(255 255 255 / 0.07);
  overflow: hidden;
}
.rank-bar i {
  display: block;
  height: 100%;
  border-radius: 4px;
  background: linear-gradient(90deg, #2ee6ff, #2563eb);
}
.rank-val {
  font-size: 13px;
  color: #ffffff;
  width: 72px;
  text-align: right;
  font-variant-numeric: tabular-nums;
  flex-shrink: 0;
}
</style>
