<script setup lang="ts">
/**
 * ResourceUsageEntryForm - 单条资源使用量录入/编辑模态框
 *
 * 字段顺序与活动数据列表一致：
 * 阶段 / 类别 / 工序 / 资源名称 / 用量 / 单位 / 单价（元）/
 * 碳排放因子 / 使用日期。
 * 单位、单价、因子随资源自动带出；成本与碳排放量保留在列表中
 * 按「用量 × 单价」「用量 × 因子 / 1000」自动计算，不在弹窗展示。
 */
import { computed, ref, watch } from 'vue'
import { useForm } from 'vee-validate'
import { toTypedSchema } from '@vee-validate/valibot'
import { useQuery } from '@pinia/colada'
import { vResourceUsageBatchItem, vResourceUsageUpdate } from '@/client/valibot.gen'
import { listResourcesQuery } from '@/client/@pinia/colada.gen'
import { useScheduleApi } from '@/composables/useScheduleApi'
import { useProjectContext } from '@/composables/useProjectContext'
import { FETCH_ALL_PAGE_SIZE } from '@/constants/pagination'
import type { ResourceCategory, ResourceUsageBatchItem, ResourceUsageUpdate, UsageType } from '@/client/types.gen'
import { categoryConfigMap } from '@/types/resource'
import BaseModal from '@/components/ui/BaseModal.vue'
import SearchableSelect from '@/components/common/SearchableSelect.vue'
import DatePicker from '@/components/common/DatePicker.vue'
import { todayIsoLocal } from '@/utils/date'
import { fmtNumber } from '@/utils/format'
import {
  usageStageOf,
  usageSubCategoryOf,
  USAGE_STAGE_LABEL,
  USAGE_STAGE_FILTER_OPTIONS,
  type UsageStage,
} from '@/utils/usageStage'

const showModal = defineModel<boolean>('show', { required: true })

const { mode, initialValue, usageDate, usageType, isSubmitting, error, title, lockedTaskId } =
  defineProps<{
    mode: 'create' | 'update'
    initialValue?: ResourceUsageBatchItem | ResourceUsageUpdate | null
    /** 列表筛选日期（作为弹窗内使用日期初始值，未筛选时默认今天） */
    usageDate?: string
    /** 当前 batch 的用量类型（实际 / 计划） */
    usageType?: UsageType
    isSubmitting?: boolean
    error?: string
    title: string
    /** 锁定工序（免选工序） */
    lockedTaskId?: number
  }>()

const emit = defineEmits<{
  submit: [data: ResourceUsageBatchItem | ResourceUsageUpdate]
  cancel: []
}>()

// 根据模式选择 schema
const validationSchema = computed(() =>
  mode === 'create' ? vResourceUsageBatchItem : vResourceUsageUpdate,
)

const { handleSubmit, errors, setValues, meta, resetForm, defineField } = useForm({
  validationSchema: toTypedSchema(validationSchema.value),
  initialValues: {
    task_id: 0,
    resource_id: 0,
    quantity: 0,
    usage_date: todayIsoLocal(),
  },
})

const [taskId, taskIdAttrs] = defineField('task_id')
const [resourceId, resourceIdAttrs] = defineField('resource_id')
const [quantity, quantityAttrs] = defineField('quantity')
const [usageDateField, usageDateFieldAttrs] = defineField('usage_date')

// 数据源
const { tasks } = useScheduleApi()
const taskSearch = ref('')
const taskOptions = computed(() => {
  const kw = taskSearch.value.trim().toLowerCase()
  return tasks.value
    .filter(
      (t) =>
        !kw ||
        (t.name ?? '').toLowerCase().includes(kw) ||
        (t.code ?? '').toLowerCase().includes(kw),
    )
    .map((t) => ({
      raw: t,
      value: t.id,
      label: t.code ? `${t.code} - ${t.name}` : t.name,
    }))
})
const { currentProjectId } = useProjectContext()
const { state: resourcesState } = useQuery(() =>
  listResourcesQuery({
    path: { project_id: currentProjectId.value! },
    query: { per_page: FETCH_ALL_PAGE_SIZE },
  }),
)
const apiResources = computed(() => resourcesState.value?.data?.items ?? [])

// ─── 阶段选项：过滤资源下拉（与列表「阶段」列同口径） ──────────
const stage = ref<UsageStage | 'all'>('all')

const filteredResources = computed(() =>
  stage.value === 'all'
    ? apiResources.value
    : apiResources.value.filter((r) => usageStageOf(r.name, r.category) === stage.value),
)

// 切换阶段后，已选资源若不在该阶段则清空重选
watch(stage, () => {
  const rid = Number(resourceId.value)
  if (rid && !filteredResources.value.some((r) => r.id === rid)) {
    setValues({ resource_id: 0 })
  }
})

// 资源 Map（类别 / 单位 / 单价 / 碳排放因子随资源自动带出）
const resourceMap = computed(() => {
  const m = new Map<
    number,
    { name: string; category: ResourceCategory; unit: string; unitPrice: number; carbonFactor: number }
  >()
  for (const r of apiResources.value) {
    m.set(r.id, {
      name: r.name,
      category: r.category,
      unit: r.unit,
      unitPrice: r.unitPrice,
      carbonFactor: r.carbonFactor,
    })
  }
  return m
})

const selectedResource = computed(() =>
  resourceId.value ? resourceMap.value.get(Number(resourceId.value)) : undefined,
)

/** 类别显示值：与列表「类别」列同口径（细分优先，回退资源类别） */
const categoryLabel = computed(() => {
  const res = selectedResource.value
  if (!res) return ''
  const st = usageStageOf(res.name, res.category)
  return usageSubCategoryOf(st, res.name, res.category) ?? categoryConfigMap[res.category].label
})

// 选中资源变化时，阶段下拉同步到该资源所属阶段（与列表「阶段」列一致）
watch(resourceId, (id) => {
  const res = resourceMap.value.get(Number(id))
  if (res) stage.value = usageStageOf(res.name, res.category)
})

// 同步 initialValue 变化到表单
watch(
  [() => lockedTaskId, () => initialValue],
  ([locked, val]) => {
    const lockedId = locked ?? null
    if (lockedId !== null) {
      setValues({ task_id: lockedId })
    }
    if (val) {
      const v = val as ResourceUsageBatchItem & ResourceUsageUpdate
      setValues({
        task_id: lockedId ?? v.task_id ?? v.taskId ?? 0,
        resource_id: v.resource_id ?? v.resourceId ?? 0,
        quantity: v.quantity ?? 0,
        usage_date: v.usage_date ?? v.usageDate ?? (usageDate || todayIsoLocal()),
      })
    }
  },
  { immediate: true },
)

// 监听 modal 打开：打开时把使用日期初始化为当前表格筛选日期（未筛选则默认今天；编辑模式回填已有日期）
watch(showModal, (open) => {
  if (open) {
    const v = initialValue as ResourceUsageBatchItem | null
    setValues({ usage_date: v?.usage_date ?? (usageDate || todayIsoLocal()) })
  } else {
    resetForm()
    stage.value = 'all'
  }
})

const onSubmit = handleSubmit(() => {
  if (mode === 'create') {
    const data: ResourceUsageBatchItem = {
      task_id: lockedTaskId ?? (Number(taskId.value) || 0),
      resource_id: Number(resourceId.value) || 0,
      usage_date: (usageDateField.value as string) || usageDate || todayIsoLocal(),
      quantity: Number(quantity.value) || 0,
    }
    emit('submit', data)
  } else {
    const data: ResourceUsageUpdate = {
      taskId: Number(taskId.value) || undefined,
      resourceId: Number(resourceId.value) || undefined,
      usageDate: (usageDateField.value as string) || undefined,
      quantity: Number(quantity.value) || undefined,
    }
    emit('submit', data)
  }
})

function closeModal() {
  showModal.value = false
  emit('cancel')
}
</script>

<template>
  <BaseModal v-model:open="showModal" :title="title" @close="closeModal">
    <form class="form-grid" @submit.prevent="onSubmit">
      <!-- 阶段（过滤资源范围，与列表「阶段」列同口径） -->
      <fieldset class="fieldset">
        <label class="fieldset-label">阶段</label>
        <select v-model="stage" class="select w-full" :disabled="isSubmitting">
          <option v-for="o in USAGE_STAGE_FILTER_OPTIONS" :key="o.value" :value="o.value">
            {{ o.label }}
          </option>
        </select>
      </fieldset>

      <!-- 类别（随资源自动带出，与列表「类别」列同口径，只读） -->
      <fieldset class="fieldset">
        <label class="fieldset-label">类别</label>
        <input class="input w-full" :value="categoryLabel" readonly />
      </fieldset>

      <!-- 工序（支持搜索） -->
      <fieldset class="fieldset">
        <label class="fieldset-label">工序</label>
        <SearchableSelect
          v-model:selected-value="taskId"
          v-model:search="taskSearch"
          v-bind="taskIdAttrs"
          :options="taskOptions"
          placeholder="请选择工序"
          :disabled="isSubmitting || lockedTaskId !== undefined"
        />
        <span v-if="errors.task_id" class="text-xs text-error">{{ errors.task_id }}</span>
      </fieldset>

      <!-- 资源名称（按所选阶段过滤） -->
      <fieldset class="fieldset">
        <label class="fieldset-label">资源名称</label>
        <select
          v-model="resourceId"
          v-bind="resourceIdAttrs"
          :disabled="isSubmitting"
          class="select w-full"
          :class="{ 'select-error': errors.resource_id }"
        >
          <option :value="0" disabled>请选择资源</option>
          <option v-for="r in filteredResources" :key="r.id" :value="r.id">
            {{ r.name }}
          </option>
        </select>
        <span v-if="errors.resource_id" class="text-xs text-error">{{ errors.resource_id }}</span>
      </fieldset>

      <!-- 用量 -->
      <fieldset class="fieldset">
        <label class="fieldset-label">
          用量 <span class="text-error" aria-hidden="true">*</span>
        </label>
        <label class="input w-full" :class="{ 'input-error': errors.quantity }">
          <input
            v-model.number="quantity"
            v-bind="quantityAttrs"
            :disabled="isSubmitting"
            class="w-full bg-transparent outline-none"
            min="0.01"
            step="0.01"
            type="number"
            placeholder="请输入用量"
          />
          <span class="text-sm text-fg-muted">{{ selectedResource?.unit || '' }}</span>
        </label>
        <span v-if="errors.quantity" class="text-xs text-error">{{ errors.quantity }}</span>
      </fieldset>

      <!-- 单位（自动带出，只读） -->
      <fieldset class="fieldset">
        <label class="fieldset-label">单位</label>
        <input class="input w-full" :value="selectedResource?.unit || ''" readonly />
      </fieldset>

      <!-- 单价（元）（自动带出，只读） -->
      <fieldset class="fieldset">
        <label class="fieldset-label">单价（元）</label>
        <input
          class="input w-full"
          :value="selectedResource ? fmtNumber(selectedResource.unitPrice, 2) : ''"
          readonly
        />
      </fieldset>

      <!-- 碳排放因子（自动带出，只读） -->
      <fieldset class="fieldset">
        <label class="fieldset-label">碳排放因子</label>
        <input
          class="input w-full"
          :value="selectedResource ? selectedResource.carbonFactor.toFixed(4) : ''"
          readonly
        />
      </fieldset>

      <!-- 使用日期（新增 / 编辑均可修改） -->
      <fieldset class="fieldset full">
        <label class="fieldset-label">
          使用日期 <span class="text-error" aria-hidden="true">*</span>
        </label>
        <DatePicker
          :model-value="usageDateField ?? ''"
          :disabled="isSubmitting"
          aria-label="使用日期"
          @update:model-value="(v) => (usageDateField = v)"
        />
        <span v-if="errors.usage_date" class="text-xs text-error">{{ errors.usage_date }}</span>
      </fieldset>

      <!-- 错误提示 -->
      <div v-if="error" class="alert alert-error alert-sm full">
        <span class="material-symbols-outlined icon-sm">error</span>
        <span class="text-sm">{{ error }}</span>
      </div>

      <!-- 操作按钮 -->
      <div class="modal-action full">
        <button type="button" class="btn btn-outline" :disabled="isSubmitting" @click="closeModal">
          取消
        </button>
        <button
          type="submit"
          class="btn btn-primary"
          :disabled="isSubmitting || !meta.valid || !Number(taskId) || !Number(resourceId)"
        >
          <span v-if="isSubmitting" class="loading loading-spinner loading-xs"></span>
          <span>确定</span>
        </button>
      </div>
    </form>
  </BaseModal>
</template>

<style scoped>
/* 设计稿 form-grid：两列等宽；full = 整行（错误提示/按钮区） */
.form-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 14px 16px;
}
.form-grid .full {
  grid-column: 1 / -1;
}
</style>
