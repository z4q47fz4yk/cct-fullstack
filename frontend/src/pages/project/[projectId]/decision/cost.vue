<script setup lang="ts">
/**
 * 决策工具 · 成本管理展示看板
 *
 * 12 栅格组织：成本 KPI → 楼栋/工序/材料构成 → 三项敏感性并排。
 * 清单口径下成本落在清单项资源上，阶段占比不强行拆分，避免单项 100% 的空饼图。
 */
import { computed, ref } from 'vue'
import PageHead from '@/components/common/PageHead.vue'
import SegmentControl, { type SegmentOption } from '@/components/common/SegmentControl.vue'
import StatCard from '@/components/common/StatCard.vue'
import ChartEmptyState from '@/components/common/ChartEmptyState.vue'
import DecisionProjectInfo from '@/components/decision/DecisionProjectInfo.vue'
import DonutBreakdown from '@/components/decision/DonutBreakdown.vue'
import HorizontalBars from '@/components/decision/HorizontalBars.vue'
import SensitivityChart from '@/components/decision/SensitivityChart.vue'
import { useDecisionCostComposition, type DecisionScope } from '@/composables/useDecisionApi'
import { useProjectApi } from '@/composables/useProjectApi'
import { fmtNumber } from '@/utils/format'
import type { DecisionSliceItem } from '@/client/types.gen'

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
const { project } = useProjectApi()

const totalCost = computed(() =>
  (data.value?.byBuilding ?? []).reduce((sum, i) => sum + i.value, 0),
)
const buildingArea = computed(() => {
  const p = project.value
  if (!p) return 0
  if ((p.building_area ?? 0) > 0) return p.building_area ?? 0
  return (p.aboveground_building_area ?? 0) + (p.underground_building_area ?? 0)
})
const unitCost = computed(() =>
  buildingArea.value > 0 && totalCost.value > 0 ? totalCost.value / buildingArea.value : null,
)

function topOf(items: DecisionSliceItem[] | undefined): DecisionSliceItem | null {
  const rows = (items ?? []).filter((i) => i.value > 0).sort((a, b) => b.value - a.value)
  return rows[0] ?? null
}
const topBuilding = computed(() => topOf(data.value?.byBuilding))
const topProcess = computed(() => topOf(data.value?.byProcess))

const materialItems = computed(() => data.value?.byMaterial ?? [])
const transportItems = computed(() => data.value?.byTransport ?? [])
const hasTransport = computed(() => transportItems.value.some((i) => i.value > 0))
const compositionClass = computed(() =>
  hasTransport.value
    ? 'grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-4 items-stretch'
    : 'grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4 items-stretch',
)

const sensitivityDescriptions = {
  carbon_price: '等权综合评分选方案；碳价折算入成本后重选，碳排放与工期取方案原值',
  irr: '等权综合评分选方案；按不同资金利率重算现值成本后重选',
  management_rate: '等权综合评分选方案；年化费率折算为每日费率，按项目总工期计取管理费',
}
</script>

<template>
  <div class="h-full flex flex-col gap-4 overflow-y-auto">
    <PageHead
      title="成本管理展示看板"
      subtitle="成本构成（楼栋 / 工序 / 材料）· 碳汇价格 / 资金利率 / 运营管理费率敏感性"
    >
      <SegmentControl v-model="scope" :options="scopeOptions" size="sm" />
    </PageHead>

    <DecisionProjectInfo />

    <div class="stat-row">
      <StatCard
        label="项目总成本"
        :value="isLoading && !data ? '—' : fmtNumber(totalCost / 10000, 2)"
        unit="万元"
        icon="account_balance_wallet"
        color="primary"
        size="sm"
      />
      <StatCard
        label="单位建筑面积成本"
        :value="unitCost == null ? '—' : fmtNumber(unitCost, 1)"
        :unit="unitCost == null ? '' : '元/m²'"
        icon="square_foot"
        color="info"
        size="sm"
      />
      <StatCard
        label="成本最高楼栋"
        :value="topBuilding?.name ?? '—'"
        icon="apartment"
        color="warning"
        size="sm"
      >
        {{ topBuilding ? `${fmtNumber(topBuilding.value / 10000, 0)} 万元` : '' }}
      </StatCard>
      <StatCard
        label="成本最高工序"
        :value="topProcess?.name ?? '—'"
        icon="layers"
        color="success"
        size="sm"
      >
        {{ topProcess ? `${fmtNumber(topProcess.value / 10000, 0)} 万元` : '' }}
      </StatCard>
    </div>

    <div v-if="isLoading && !data" class="skeleton h-64 rounded-lg" />
    <div v-else-if="error && !data" class="panel p-6 text-center text-sm text-error">
      成本构成加载失败
    </div>
    <template v-else>
      <div :class="compositionClass">
        <section class="panel p-4 flex flex-col gap-3 min-w-0">
          <div class="flex items-center justify-between gap-2">
            <h2 class="section-title !mb-0">成本构成 · 按楼栋</h2>
            <span class="text-[11px] text-fg-subtle">清单口径</span>
          </div>
          <div v-if="(data?.byBuilding?.length ?? 0) > 0" class="flex-1 flex items-center">
            <DonutBreakdown
              :items="data?.byBuilding ?? []"
              format="wan"
              :max-items="7"
              orientation="vertical"
              class="w-full"
            />
          </div>
          <ChartEmptyState v-else icon="pie_chart" title="暂无楼栋成本数据" />
        </section>

        <section class="panel p-4 flex flex-col gap-3 min-w-0">
          <div class="flex items-center justify-between gap-2">
            <h2 class="section-title !mb-0">成本构成 · 按工序</h2>
            <span class="text-[11px] text-fg-subtle">{{ data?.byProcess?.length ?? 0 }} 类</span>
          </div>
          <div v-if="(data?.byProcess?.length ?? 0) > 0" class="flex-1 flex items-center">
            <DonutBreakdown
              :items="data?.byProcess ?? []"
              format="wan"
              :max-items="7"
              orientation="vertical"
              class="w-full"
            />
          </div>
          <ChartEmptyState v-else icon="pie_chart" title="暂无工序成本数据" />
        </section>

        <section class="panel p-4 flex flex-col gap-3 min-w-0">
          <div class="flex items-center justify-between gap-2">
            <h2 class="section-title !mb-0">成本构成 · 按材料</h2>
            <span class="text-[11px] text-fg-subtle">Top 10</span>
          </div>
          <div v-if="materialItems.length > 0" class="flex-1">
            <HorizontalBars
              :items="materialItems"
              format="wan"
              :max-items="10"
              :height="280"
              :label-width="136"
            />
          </div>
          <ChartEmptyState
            v-else
            icon="inventory_2"
            title="暂无材料成本数据"
            description="清单综合单价对应的材料资源为空"
          />
        </section>

        <section v-if="hasTransport" class="panel p-4 flex flex-col gap-3 min-w-0">
          <div class="flex items-center justify-between gap-2">
            <h2 class="section-title !mb-0">成本构成 · 按运输</h2>
            <span class="text-[11px] text-fg-subtle">Top 10</span>
          </div>
          <div class="flex-1">
            <HorizontalBars
              :items="transportItems"
              format="wan"
              :max-items="10"
              :height="280"
              :label-width="136"
            />
          </div>
        </section>
      </div>

      <p class="text-[11px] text-fg-subtle -mt-1">
        成本口径为清单综合单价（含主材、损耗、辅材、人工、机械、管理费及利润）；运输成本未单列时，运输质量与排放见碳排放看板。
      </p>

      <div class="grid grid-cols-1 xl:grid-cols-3 gap-4 items-stretch">
        <SensitivityChart
          kind="carbon_price"
          title="碳汇价格敏感性"
          :description="sensitivityDescriptions.carbon_price"
          compact
        />
        <SensitivityChart
          kind="irr"
          title="资金利率敏感性"
          :description="sensitivityDescriptions.irr"
          compact
        />
        <SensitivityChart
          kind="management_rate"
          title="年化运营管理费率敏感性"
          :description="sensitivityDescriptions.management_rate"
          compact
        />
      </div>
    </template>
  </div>
</template>
