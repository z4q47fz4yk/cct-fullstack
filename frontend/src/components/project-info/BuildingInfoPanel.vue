<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { useProjectContext } from '@/composables/useProjectContext'
import { useStructureApi } from '@/composables/useStructureApi'
import { useProjectApi } from '@/composables/useProjectApi'
import { useConfirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'
import { formatHttpError } from '@/utils/error'
import { fmtNumber } from '@/utils/format'
import { loadProjectExtras } from '@/utils/projectExtras'
import BaseModal from '@/components/ui/BaseModal.vue'
import TableEmptyState from '@/components/common/TableEmptyState.vue'
import PaginationBar from '@/components/common/PaginationBar.vue'
import {
  BUILDING_CATEGORY_OPTIONS,
  BUILDING_TYPE_GROUPS,
  FIRE_RESISTANCE_LEVEL_OPTIONS,
  FOUNDATION_LEVEL_OPTIONS,
  PILE_FOUNDATION_LEVEL_OPTIONS,
  SAFETY_LEVEL_OPTIONS,
  SEISMIC_INTENSITY_OPTIONS,
  STRUCTURE_TYPE_OPTIONS,
  WATERPROOF_LEVEL_OPTIONS,
} from '@/constants/projectSettings'
import type { BuildingResp } from '@/client/types.gen'

/**
 * 楼栋信息面板：项目信息页「楼栋信息」页签。
 *
 * 清单承载建筑概况 / 结构概况 / 碳排放指标 / 成本指标全部字段；
 * 新增 / 编辑以单卡片弹窗承载全部字段（与区块编辑一致），
 * 新增时按项目现有概况信息预填，可直接保存生成一条记录。
 */

const {
  blocks,
  buildings,
  isLoadingBuildings,
  createBuilding,
  updateBuilding,
  deleteBuilding,
  isSubmitting,
} = useStructureApi()
const { project } = useProjectApi()
const { currentProjectId } = useProjectContext()
const { confirmDanger } = useConfirm()
const { notifySuccess } = useToast()

const blockNameById = computed(() => new Map(blocks.value.map((b) => [b.id, b.name])))

function blockName(blockId: number | null | undefined): string {
  if (blockId == null) return ''
  return blockNameById.value.get(blockId) ?? ''
}

/** 总建筑面积 = 地上 + 地下（自动汇总，与项目概况口径一致） */
function totalAreaOf(u: number | null | undefined, a: number | null | undefined): number | null {
  const sum = (u ?? 0) + (a ?? 0)
  return sum > 0 ? sum : null
}

/** 层数展示：地上 X / 地下 Y */
function floorsLabel(b: BuildingResp): string {
  const parts: string[] = []
  if (b.abovegroundFloors != null) parts.push(`上 ${b.abovegroundFloors}`)
  if (b.undergroundFloors != null) parts.push(`下 ${b.undergroundFloors}`)
  return parts.length > 0 ? parts.join(' / ') : ''
}

function fmt(v: number | null | undefined, digits = 2): string {
  return v != null ? fmtNumber(v, digits) : ''
}

function text(v: string | null | undefined): string {
  return v || ''
}

// ─── 清单分页（客户端） ────────────────────────────────────
const currentPage = ref(1)
const pageSize = ref(10)
const pagedBuildings = computed(() => {
  const start = (currentPage.value - 1) * pageSize.value
  return buildings.value.slice(start, start + pageSize.value)
})
watch([() => buildings.value.length, pageSize], () => {
  const pages = Math.max(1, Math.ceil(buildings.value.length / pageSize.value))
  if (currentPage.value > pages) currentPage.value = pages
})

// 可空数字输入：空字符串归一为 null（HTML number input 没有原生的 null 表达）
function parseNullableNumber(raw: string): number | null {
  const trimmed = raw.trim()
  if (trimmed === '') return null
  const n = Number(trimmed)
  return Number.isNaN(n) ? null : n
}

// ─── 表单状态（下方卡片 = 新增 / 编辑表单） ─────────────────

interface BuildingFormState {
  name: string
  blockId: number | null
  description: string
  // 建筑概况
  landArea: number | null
  buildingArea: number | null
  undergroundBuildingArea: number | null
  abovegroundBuildingArea: number | null
  buildingType: string | null
  buildingCategory: string | null
  // 结构概况
  structureType: string | null
  structuralSafetyLevel: string | null
  foundationDesignLevel: string | null
  pileFoundationDesignLevel: string | null
  fireResistanceLevel: string | null
  seismicFortificationIntensity: string | null
  undergroundWaterproofLevel: string | null
  prefabricationRate: number | null
  designServiceLife: number | null
  abovegroundFloors: number | null
  undergroundFloors: number | null
  buildingHeight: number | null
  // 碳排放指标
  constructionCarbonEmissionLimit: number | null
  carbonEmissionLimitProduction: number | null
  carbonEmissionLimitTransport: number | null
  carbonEmissionLimitConstruction: number | null
  // 成本指标
  totalCostLimit: number | null
}

function emptyForm(): BuildingFormState {
  return {
    name: '',
    blockId: null,
    description: '',
    landArea: null,
    buildingArea: null,
    undergroundBuildingArea: null,
    abovegroundBuildingArea: null,
    buildingType: null,
    buildingCategory: null,
    structureType: null,
    structuralSafetyLevel: null,
    foundationDesignLevel: null,
    pileFoundationDesignLevel: null,
    fireResistanceLevel: null,
    seismicFortificationIntensity: null,
    undergroundWaterproofLevel: null,
    prefabricationRate: null,
    designServiceLife: null,
    abovegroundFloors: null,
    undergroundFloors: null,
    buildingHeight: null,
    constructionCarbonEmissionLimit: null,
    carbonEmissionLimitProduction: null,
    carbonEmissionLimitTransport: null,
    carbonEmissionLimitConstruction: null,
    totalCostLimit: null,
  }
}

/** 按项目现有概况信息预填（「将现有的信息生成一条保存到清单」） */
function prefillFromProject(): BuildingFormState {
  const form = emptyForm()
  const p = project.value
  if (!p) return form
  const extras = loadProjectExtras(p.id)
  form.landArea = p.land_area ?? null
  form.buildingArea = p.building_area ?? null
  form.undergroundBuildingArea = p.underground_building_area ?? null
  form.abovegroundBuildingArea = p.aboveground_building_area ?? null
  form.buildingType = extras.building_type ?? null
  form.buildingCategory = extras.building_category ?? null
  form.structureType = p.structure_types?.[0] ?? null
  form.structuralSafetyLevel = p.structural_safety_level ?? null
  form.foundationDesignLevel = p.foundation_design_level ?? null
  form.pileFoundationDesignLevel = p.pile_foundation_design_level ?? null
  form.fireResistanceLevel = p.fire_resistance_level ?? null
  form.seismicFortificationIntensity = p.seismic_fortification_intensity ?? null
  form.undergroundWaterproofLevel = p.underground_waterproof_level ?? null
  form.prefabricationRate = p.prefabrication_rate ?? null
  form.designServiceLife = p.design_service_life ?? null
  form.constructionCarbonEmissionLimit = p.construction_carbon_emission_limit ?? null
  form.carbonEmissionLimitProduction = extras.carbon_emission_limit_production ?? null
  form.carbonEmissionLimitTransport = extras.carbon_emission_limit_transport ?? null
  form.carbonEmissionLimitConstruction = extras.carbon_emission_limit_construction ?? null
  form.totalCostLimit = p.total_cost_limit ?? extras.total_cost_limit ?? null
  return form
}

const form = reactive<BuildingFormState>(prefillFromProject())
const editingBuilding = ref<BuildingResp | null>(null)
const showForm = ref(false)
const formError = ref('')

/** 表单内自动汇总的总建筑面积 */
const formTotalArea = computed(() =>
  totalAreaOf(form.undergroundBuildingArea, form.abovegroundBuildingArea),
)

function buildingToForm(b: BuildingResp): BuildingFormState {
  return {
    name: b.name,
    blockId: b.blockId ?? null,
    description: b.description ?? '',
    landArea: b.landArea ?? null,
    buildingArea: b.buildingArea ?? null,
    undergroundBuildingArea: b.undergroundBuildingArea ?? null,
    abovegroundBuildingArea: b.abovegroundBuildingArea ?? null,
    buildingType: b.buildingType ?? null,
    buildingCategory: b.buildingCategory ?? null,
    structureType: b.structureType ?? null,
    structuralSafetyLevel: b.structuralSafetyLevel ?? null,
    foundationDesignLevel: b.foundationDesignLevel ?? null,
    pileFoundationDesignLevel: b.pileFoundationDesignLevel ?? null,
    fireResistanceLevel: b.fireResistanceLevel ?? null,
    seismicFortificationIntensity: b.seismicFortificationIntensity ?? null,
    undergroundWaterproofLevel: b.undergroundWaterproofLevel ?? null,
    prefabricationRate: b.prefabricationRate ?? null,
    designServiceLife: b.designServiceLife ?? null,
    abovegroundFloors: b.abovegroundFloors ?? null,
    undergroundFloors: b.undergroundFloors ?? null,
    buildingHeight: b.buildingHeight ?? null,
    constructionCarbonEmissionLimit: b.constructionCarbonEmissionLimit ?? null,
    carbonEmissionLimitProduction: b.carbonEmissionLimitProduction ?? null,
    carbonEmissionLimitTransport: b.carbonEmissionLimitTransport ?? null,
    carbonEmissionLimitConstruction: b.carbonEmissionLimitConstruction ?? null,
    totalCostLimit: b.totalCostLimit ?? null,
  }
}

/** 新增：重置并按项目现有信息预填 */
function openCreate() {
  editingBuilding.value = null
  Object.assign(form, prefillFromProject())
  formError.value = ''
  showForm.value = true
}

/** 编辑：回填清单行到弹窗表单 */
function openEdit(building: BuildingResp) {
  editingBuilding.value = building
  Object.assign(form, buildingToForm(building))
  formError.value = ''
  showForm.value = true
}

async function handleFormSubmit() {
  const name = form.name.trim()
  if (!name) {
    formError.value = '请输入楼栋名称'
    return
  }
  formError.value = ''
  const body = {
    name,
    blockId: form.blockId,
    description: form.description.trim() || null,
    landArea: form.landArea,
    buildingArea: form.buildingArea,
    undergroundBuildingArea: form.undergroundBuildingArea,
    abovegroundBuildingArea: form.abovegroundBuildingArea,
    buildingType: form.buildingType,
    buildingCategory: form.buildingCategory,
    structureType: form.structureType,
    structuralSafetyLevel: form.structuralSafetyLevel,
    foundationDesignLevel: form.foundationDesignLevel,
    pileFoundationDesignLevel: form.pileFoundationDesignLevel,
    fireResistanceLevel: form.fireResistanceLevel,
    seismicFortificationIntensity: form.seismicFortificationIntensity,
    undergroundWaterproofLevel: form.undergroundWaterproofLevel,
    prefabricationRate: form.prefabricationRate,
    designServiceLife: form.designServiceLife,
    abovegroundFloors: form.abovegroundFloors,
    undergroundFloors: form.undergroundFloors,
    buildingHeight: form.buildingHeight,
    constructionCarbonEmissionLimit: form.constructionCarbonEmissionLimit,
    carbonEmissionLimitProduction: form.carbonEmissionLimitProduction,
    carbonEmissionLimitTransport: form.carbonEmissionLimitTransport,
    carbonEmissionLimitConstruction: form.carbonEmissionLimitConstruction,
    totalCostLimit: form.totalCostLimit,
  }
  try {
    if (editingBuilding.value) {
      await updateBuilding({
        path: { project_id: currentProjectId.value!, id: editingBuilding.value.id },
        body,
      })
      notifySuccess('楼栋已更新')
    } else {
      await createBuilding({ path: { project_id: currentProjectId.value! }, body })
      notifySuccess('楼栋已创建')
    }
    showForm.value = false
  } catch (e) {
    formError.value = formatHttpError(e, '保存失败，请重试')
  }
}

async function handleDelete(building: BuildingResp) {
  const { confirmed } = await confirmDanger(
    `确定要删除楼栋「${building.name}」吗？关联的工序将解除关联（不会被删除）。`,
  )
  if (!confirmed) return
  try {
    await deleteBuilding({ path: { project_id: currentProjectId.value!, id: building.id } })
    notifySuccess('楼栋已删除')
  } catch (e) {
    console.error('Delete building failed:', e)
  }
}

// ─── 表单字段配置（数字 / 下拉，按卡片分组） ─────────────────

interface NumberFieldCfg {
  key: keyof BuildingFormState
  label: string
  unit: string
  step?: number
  max?: number
  placeholder?: string
}

interface SelectFieldCfg {
  key: keyof BuildingFormState
  label: string
  options: readonly string[]
}

const overviewNumberFields: NumberFieldCfg[] = [
  { key: 'abovegroundBuildingArea', label: '地上建筑面积（m²）', unit: 'm²', step: 0.01 },
  { key: 'undergroundBuildingArea', label: '地下建筑面积（m²）', unit: 'm²', step: 0.01 },
  { key: 'landArea', label: '占地面积（m²）', unit: 'm²', step: 0.01 },
  { key: 'buildingArea', label: '建筑面积（m²）', unit: 'm²', step: 0.01 },
]

const structureSelectFields: SelectFieldCfg[] = [
  { key: 'structureType', label: '各楼宇结构形式', options: STRUCTURE_TYPE_OPTIONS },
  { key: 'structuralSafetyLevel', label: '结构安全等级', options: SAFETY_LEVEL_OPTIONS },
  { key: 'foundationDesignLevel', label: '基础设计等级', options: FOUNDATION_LEVEL_OPTIONS },
  {
    key: 'pileFoundationDesignLevel',
    label: '桩基设计等级（选填）',
    options: PILE_FOUNDATION_LEVEL_OPTIONS,
  },
  { key: 'fireResistanceLevel', label: '建筑耐火等级', options: FIRE_RESISTANCE_LEVEL_OPTIONS },
  {
    key: 'seismicFortificationIntensity',
    label: '抗震设防烈度',
    options: SEISMIC_INTENSITY_OPTIONS,
  },
  {
    key: 'undergroundWaterproofLevel',
    label: '地下工程防水等级',
    options: WATERPROOF_LEVEL_OPTIONS,
  },
]

const structureNumberFields: NumberFieldCfg[] = [
  { key: 'prefabricationRate', label: '装配率（%）', unit: '%', step: 1, max: 100 },
  { key: 'designServiceLife', label: '设计使用年限（年）', unit: '年', step: 1 },
  { key: 'abovegroundFloors', label: '地上层数', unit: '层', step: 1 },
  { key: 'undergroundFloors', label: '地下层数', unit: '层', step: 1 },
  { key: 'buildingHeight', label: '建筑高度（m）', unit: 'm', step: 0.01 },
]

const carbonNumberFields: NumberFieldCfg[] = [
  {
    key: 'constructionCarbonEmissionLimit',
    label: '施工阶段碳排放总量指标（tCO₂e）',
    unit: 'tCO₂e',
    step: 0.01,
  },
  {
    key: 'carbonEmissionLimitProduction',
    label: '建材生产阶段碳排放量指标（tCO₂e）',
    unit: 'tCO₂e',
    step: 0.01,
  },
  {
    key: 'carbonEmissionLimitTransport',
    label: '建材运输阶段碳排放量指标（tCO₂e）',
    unit: 'tCO₂e',
    step: 0.01,
  },
  {
    key: 'carbonEmissionLimitConstruction',
    label: '建筑建造阶段碳排放量指标（tCO₂e）',
    unit: 'tCO₂e',
    step: 0.01,
  },
]

const costNumberFields: NumberFieldCfg[] = [
  { key: 'totalCostLimit', label: '施工阶段总成本指标（万元）', unit: '万元', step: 0.01 },
]
</script>

<template>
  <div class="space-y-4">
    <!-- 楼栋清单：承载建筑概况 / 结构概况 / 碳排放指标 / 成本指标字段 -->
    <section class="panel p-0" aria-labelledby="building-info-title">
      <div class="card-head">
        <h2 id="building-info-title" class="section-title m-0">
          楼栋清单
          <span class="text-xs font-num text-fg-muted font-normal">{{ buildings.length }}</span>
        </h2>
        <div class="toolbar">
          <button class="btn btn-primary gap-1" :disabled="isLoadingBuildings" @click="openCreate">
            <span class="material-symbols-outlined icon-sm">add</span>
            新增楼栋
          </button>
        </div>
      </div>
      <div class="overflow-x-auto px-4">
        <table class="table">
          <thead>
            <tr>
              <th>楼栋名称</th>
              <th>所属区块</th>
              <th>建筑类型</th>
              <th>建筑分类</th>
              <th>结构形式</th>
              <th class="table-num">总建筑面积（m²）</th>
              <th>楼层（地上/地下）</th>
              <th class="w-[120px] text-center">操作</th>
            </tr>
          </thead>
          <tbody>
            <template v-if="!isLoadingBuildings && pagedBuildings.length > 0">
              <tr
                v-for="building in pagedBuildings"
                :key="building.id"
                class="hover:bg-base-300/30"
              >
                <td>
                  <span class="font-medium text-base-content whitespace-nowrap">
                    {{ building.name }}
                  </span>
                </td>
                <td>
                  <span v-if="building.blockId != null" class="badge badge-primary badge-sm">
                    {{ blockName(building.blockId) }}
                  </span>
                  <span v-else class="text-sm text-neutral-content italic">未关联</span>
                </td>
                <td class="text-fg-muted whitespace-nowrap">{{ text(building.buildingType) }}</td>
                <td class="text-fg-muted whitespace-nowrap">
                  {{ text(building.buildingCategory) }}
                </td>
                <td class="text-fg-muted whitespace-nowrap">{{ text(building.structureType) }}</td>
                <td class="table-num">
                  <span class="font-num">
                    {{
                      fmt(
                        totalAreaOf(
                          building.undergroundBuildingArea,
                          building.abovegroundBuildingArea,
                        ),
                      )
                    }}
                  </span>
                </td>
                <td class="text-fg-muted text-nowrap">{{ floorsLabel(building) }}</td>
                <td>
                  <div class="flex items-center justify-center gap-1">
                    <button
                      type="button"
                      class="action-text"
                      title="编辑楼栋"
                      @click="openEdit(building)"
                    >
                      编辑
                    </button>
                    <button
                      type="button"
                      class="action-text action-delete"
                      title="删除楼栋"
                      @click="handleDelete(building)"
                    >
                      删除
                    </button>
                  </div>
                </td>
              </tr>
            </template>
            <tr v-else-if="isLoadingBuildings">
              <td colspan="8" class="text-center py-10">
                <span class="loading loading-spinner loading-md text-primary" />
              </td>
            </tr>
            <TableEmptyState
              v-else
              :colspan="8"
              title="暂无楼栋"
              description="点击右上角「新增楼栋」创建第一个楼栋记录"
              icon="apartment"
            />
          </tbody>
        </table>
      </div>
      <div v-if="buildings.length > 0" class="border-t border-base-content/5">
        <PaginationBar
          v-model:current="currentPage"
          v-model:page-size="pageSize"
          :total="buildings.length"
        />
      </div>
    </section>

    <!-- 新增 / 编辑楼栋弹窗（单卡片，字段不再分多张卡片） -->
    <BaseModal
      v-model:open="showForm"
      :title="editingBuilding ? '编辑楼栋' : '新增楼栋'"
      class="max-w-4xl"
      @close="showForm = false"
    >
      <form class="space-y-4" @submit.prevent="handleFormSubmit">
        <div class="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          <div class="fieldset">
            <label class="fieldset-label" for="bld-name">
              楼栋名称 <span class="text-error" aria-hidden="true">*</span>
            </label>
            <input
              id="bld-name"
              v-model="form.name"
              class="input w-full"
              placeholder="如：1# 楼"
              type="text"
            />
          </div>

          <div class="fieldset">
            <label class="fieldset-label" for="bld-block">所属区块</label>
            <select id="bld-block" v-model="form.blockId" class="select w-full">
              <option :value="null">不关联区块</option>
              <option v-for="block in blocks" :key="block.id" :value="block.id">
                {{ block.name }}
              </option>
            </select>
          </div>

          <div class="fieldset md:col-span-2">
            <label class="fieldset-label" for="bld-description">描述</label>
            <input
              id="bld-description"
              v-model="form.description"
              class="input w-full"
              placeholder="可选"
              type="text"
            />
          </div>

          <p class="col-span-full text-xs font-medium text-fg-muted">建筑概况</p>

          <div v-for="f in overviewNumberFields" :key="f.key" class="fieldset">
            <label class="fieldset-label" :for="`bld-${f.key}`">{{ f.label }}</label>
            <label class="input flex w-full items-center gap-2">
              <input
                :id="`bld-${f.key}`"
                :value="(form[f.key] as number | null) ?? ''"
                class="w-full bg-transparent outline-none"
                type="number"
                min="0"
                :step="f.step ?? 0.01"
                placeholder="0"
                @input="
                  (e) =>
                    ((form[f.key] as number | null) = parseNullableNumber(
                      (e.target as HTMLInputElement).value,
                    ))
                "
              />
              <span class="shrink-0 text-sm text-fg-muted">{{ f.unit }}</span>
            </label>
          </div>

          <div class="fieldset">
            <label class="fieldset-label" for="bld-total-area">总建筑面积（m²）</label>
            <div
              id="bld-total-area"
              class="input flex w-full items-center gap-2 bg-base-content/5"
              aria-live="polite"
            >
              <span class="flex-1 text-base-content">
                {{ formTotalArea != null ? fmtNumber(formTotalArea, 2) : '' }}
              </span>
              <span class="shrink-0 text-sm text-fg-muted">m²</span>
            </div>
          </div>

          <div class="fieldset">
            <label class="fieldset-label" for="bld-building-type">建筑类型</label>
            <select id="bld-building-type" v-model="form.buildingType" class="select w-full">
              <option :value="null">请选择</option>
              <template v-for="group in BUILDING_TYPE_GROUPS" :key="group.label">
                <optgroup v-if="group.options.length > 0" :label="group.label">
                  <option v-for="opt in group.options" :key="opt" :value="opt">
                    {{ opt }}
                  </option>
                </optgroup>
                <option v-else :value="group.label">{{ group.label }}</option>
              </template>
            </select>
          </div>

          <div class="fieldset">
            <label class="fieldset-label" for="bld-building-category">建筑分类</label>
            <select
              id="bld-building-category"
              v-model="form.buildingCategory"
              class="select w-full"
            >
              <option :value="null">请选择</option>
              <option v-for="opt in BUILDING_CATEGORY_OPTIONS" :key="opt" :value="opt">
                {{ opt }}
              </option>
            </select>
          </div>

          <p class="col-span-full text-xs font-medium text-fg-muted">结构概况</p>

          <div v-for="f in structureSelectFields" :key="f.key" class="fieldset">
            <label class="fieldset-label" :for="`bld-${f.key}`">{{ f.label }}</label>
            <select
              :id="`bld-${f.key}`"
              v-model="form[f.key] as string | null"
              class="select w-full"
            >
              <option :value="null">请选择</option>
              <option v-for="opt in f.options" :key="opt" :value="opt">{{ opt }}</option>
            </select>
          </div>

          <div v-for="f in structureNumberFields" :key="f.key" class="fieldset">
            <label class="fieldset-label" :for="`bld-${f.key}`">{{ f.label }}</label>
            <label class="input flex w-full items-center gap-2">
              <input
                :id="`bld-${f.key}`"
                :value="(form[f.key] as number | null) ?? ''"
                class="w-full bg-transparent outline-none"
                type="number"
                min="0"
                :max="f.max"
                :step="f.step ?? 1"
                placeholder="0"
                @input="
                  (e) =>
                    ((form[f.key] as number | null) = parseNullableNumber(
                      (e.target as HTMLInputElement).value,
                    ))
                "
              />
              <span class="shrink-0 text-sm text-fg-muted">{{ f.unit }}</span>
            </label>
          </div>

          <p class="col-span-full text-xs font-medium text-fg-muted">碳排放指标</p>

          <div v-for="f in carbonNumberFields" :key="f.key" class="fieldset">
            <label class="fieldset-label" :for="`bld-${f.key}`">{{ f.label }}</label>
            <label class="input flex w-full items-center gap-2">
              <input
                :id="`bld-${f.key}`"
                :value="(form[f.key] as number | null) ?? ''"
                class="w-full bg-transparent outline-none"
                type="number"
                min="0"
                :step="f.step ?? 0.01"
                placeholder="0"
                @input="
                  (e) =>
                    ((form[f.key] as number | null) = parseNullableNumber(
                      (e.target as HTMLInputElement).value,
                    ))
                "
              />
              <span class="shrink-0 text-sm text-fg-muted">{{ f.unit }}</span>
            </label>
          </div>

          <p class="col-span-full text-xs font-medium text-fg-muted">成本指标</p>

          <div v-for="f in costNumberFields" :key="f.key" class="fieldset">
            <label class="fieldset-label" :for="`bld-${f.key}`">{{ f.label }}</label>
            <label class="input flex w-full items-center gap-2">
              <input
                :id="`bld-${f.key}`"
                :value="(form[f.key] as number | null) ?? ''"
                class="w-full bg-transparent outline-none"
                type="number"
                min="0"
                :step="f.step ?? 0.01"
                placeholder="0"
                @input="
                  (e) =>
                    ((form[f.key] as number | null) = parseNullableNumber(
                      (e.target as HTMLInputElement).value,
                    ))
                "
              />
              <span class="shrink-0 text-sm text-fg-muted">{{ f.unit }}</span>
            </label>
          </div>
        </div>

        <div v-if="formError" class="alert alert-error alert-sm" role="alert">
          <span class="material-symbols-outlined icon-sm">error</span>
          <span class="text-sm">{{ formError }}</span>
        </div>
        <div class="modal-action">
          <button class="btn btn-ghost" type="button" @click="showForm = false">取消</button>
          <button class="btn btn-primary" type="submit" :disabled="isSubmitting">
            <span v-if="isSubmitting" class="loading loading-spinner loading-xs"></span>
            {{ editingBuilding ? '保存' : '创建' }}
          </button>
        </div>
      </form>
    </BaseModal>
  </div>
</template>
