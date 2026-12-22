<script setup lang="ts">
import type { TaskCreate, TaskUpdate, TaskResp } from '@/client'
import { computed, ref, watch } from 'vue'
import { useForm } from 'vee-validate'
import { toTypedSchema } from '@vee-validate/valibot'
import { vTaskCreate, vTaskUpdate } from '@/client/valibot.gen'
import { useStructureApi } from '@/composables/useStructureApi'
import { useTagApi } from '@/composables/useTagApi'
import MultiSelect from '@/components/common/MultiSelect.vue'

const {
  mode,
  initialData,
  initialTagIds = [],
  isSubmitting,
  error,
} = defineProps<{
  mode: 'create' | 'edit'
  initialData?: TaskResp
  /** 编辑时任务当前已挂载的标签 ID */
  initialTagIds?: number[]
  isSubmitting?: boolean
  error?: string | null
}>()

const emit = defineEmits<{
  submit: [data: TaskCreate | TaskUpdate, tagIds: number[]]
  cancel: []
}>()

// 项目空间结构（关联区块多选 / 关联楼栋单选）
const { blocks, buildings } = useStructureApi()
const blockOptions = computed(() =>
  blocks.value.map((b) => ({
    value: b.id,
    label: b.code ? `${b.name}（${b.code}）` : b.name,
  })),
)
const sortedBuildings = computed(() =>
  [...buildings.value].sort((a, b) => a.name.localeCompare(b.name, 'zh-CN', { numeric: true })),
)

const { tags: catalogTags } = useTagApi()
// 默认分类标签由系统自动命中，不允许手工挂载；按展示分组归类
const assignableTags = computed(() => catalogTags.value.filter((t) => !t.isDefault))
const tagOptions = computed(() =>
  assignableTags.value.map((t) => ({
    value: t.id,
    label: t.name,
    group: t.group?.trim() || '未分组',
  })),
)
const checkedTagIds = ref<Array<number | string>>([])

// 验收窗口：不参与多目标优化、由外部日历决定的工序（如验收）
const windowEnabled = ref(false)
const windowDayRows = ref<Array<number | null>>([])

function addWindowRow() {
  windowDayRows.value.push(null)
}

function removeWindowRow(index: number) {
  windowDayRows.value.splice(index, 1)
}

// 勾选后至少保留一行输入框
watch(windowEnabled, (enabled) => {
  if (enabled && windowDayRows.value.length === 0) addWindowRow()
})

function setWindowDay(index: number, event: Event) {
  const raw = (event.target as HTMLInputElement).value
  windowDayRows.value[index] = raw === '' ? null : Number(raw)
}

function isValidWindowDay(day: number | null): day is number {
  return typeof day === 'number' && Number.isInteger(day) && day >= 1
}

const windowInvalid = computed(() => {
  if (!windowEnabled.value) return false
  return windowDayRows.value.length === 0 || !windowDayRows.value.every(isValidWindowDay)
})

function normalizedWindowDays(): number[] {
  return [...new Set(windowDayRows.value.filter(isValidWindowDay))].sort((a, b) => a - b)
}

// 可空数字输入：空字符串归一为 null（HTML number input 没有原生的 null 表达）
function parseNullableNumber(raw: string): number | null {
  const trimmed = raw.trim()
  if (trimmed === '') return null
  const n = Number(trimmed)
  return Number.isNaN(n) ? null : n
}

// 选择 schema
const validationSchema = computed(() => (mode === 'create' ? vTaskCreate : vTaskUpdate))

// 初始化表单
const { handleSubmit, resetForm, errors, setValues, meta, defineField } = useForm({
  validationSchema: toTypedSchema(validationSchema.value),
  initialValues: {
    name: '',
    duration: 1,
    code: '',
    description: '',
    category: '',
    quantity: null as number | null,
    quantityUnit: '',
    areaFactor: null as number | null,
    completed: 0,
    blockIds: [] as number[],
    buildingId: null as number | null,
  },
})

const [name, nameAttrs] = defineField('name')
const [duration, durationAttrs] = defineField('duration')
const [code, codeAttrs] = defineField('code')
const [description, descriptionAttrs] = defineField('description')
const [category, categoryAttrs] = defineField('category')
const [quantity, quantityAttrs] = defineField('quantity')
const [quantityUnit, quantityUnitAttrs] = defineField('quantityUnit')
const [areaFactor, areaFactorAttrs] = defineField('areaFactor')
const [completed, completedAttrs] = defineField('completed')
const [blockIds] = defineField('blockIds')
const [buildingId, buildingIdAttrs] = defineField('buildingId')

// 编辑模式初始化
watch(
  [() => initialData, () => initialTagIds],
  ([data, tagIds]) => {
    checkedTagIds.value = [...tagIds]
    if (data && mode === 'edit') {
      setValues({
        ...data,
        blockIds: [...(data.blockIds ?? [])],
      })
      windowEnabled.value = (data.windowDays?.length ?? 0) > 0
      windowDayRows.value = data.windowDays?.length ? [...data.windowDays] : []
    } else {
      windowEnabled.value = false
      windowDayRows.value = []
    }
  },
  { immediate: true },
)

// 提交处理
const onSubmit = handleSubmit((values) => {
  if (windowInvalid.value) return
  const normalizedBlockIds = (values.blockIds ?? []).map(Number)
  if (mode === 'edit' && initialData) {
    // 只发送变化的字段
    const updateData: TaskUpdate = {}
    if (values.code !== initialData.code) updateData.code = values.code
    if (values.name !== initialData.name) updateData.name = values.name
    if (values.description !== initialData.description) updateData.description = values.description
    if ((values.category ?? '') !== (initialData.category ?? '')) {
      updateData.category = values.category ?? ''
    }
    if ((values.quantity ?? null) !== (initialData.quantity ?? null)) {
      updateData.quantity = values.quantity ?? null
    }
    if ((values.quantityUnit ?? '') !== (initialData.quantityUnit ?? '')) {
      updateData.quantityUnit = values.quantityUnit ?? ''
    }
    if ((values.areaFactor ?? null) !== (initialData.areaFactor ?? null)) {
      updateData.areaFactor = values.areaFactor ?? null
    }
    if ((values.buildingId ?? null) !== (initialData.buildingId ?? null)) {
      updateData.buildingId = values.buildingId ?? null
    }
    if (values.duration !== initialData.duration) updateData.duration = values.duration
    if (values.completed !== initialData.completed) updateData.completed = values.completed
    const prevBlocks = [...(initialData.blockIds ?? [])].sort((a, b) => a - b)
    const nextBlocks = [...normalizedBlockIds].sort((a, b) => a - b)
    if (JSON.stringify(prevBlocks) !== JSON.stringify(nextBlocks)) {
      updateData.blockIds = normalizedBlockIds
    }
    const prevWindowDays = initialData.windowDays?.length
      ? [...initialData.windowDays].sort((a, b) => a - b)
      : null
    const nextWindowDays = windowEnabled.value ? normalizedWindowDays() : null
    if (JSON.stringify(prevWindowDays) !== JSON.stringify(nextWindowDays)) {
      updateData.windowDays = nextWindowDays
    }
    emit('submit', updateData, checkedTagIds.value.map(Number))
  } else {
    emit(
      'submit',
      {
        ...values,
        category: values.category ?? '',
        quantity: values.quantity ?? null,
        quantityUnit: values.quantityUnit ?? '',
        areaFactor: values.areaFactor ?? null,
        buildingId: values.buildingId ?? null,
        blockIds: normalizedBlockIds,
        windowDays: windowEnabled.value ? normalizedWindowDays() : null,
      } as TaskCreate,
      checkedTagIds.value.map(Number),
    )
  }
})

// 取消
function handleCancel() {
  resetForm()
  emit('cancel')
}
</script>

<template>
  <form class="task-form space-y-4" @submit.prevent="onSubmit">
    <!-- 除任务描述独占一行外，其余字段一行两个 -->
    <div class="grid grid-cols-2 gap-4">
      <!-- 任务编码 -->
      <fieldset class="fieldset">
        <legend class="fieldset-legend">
          任务编码 <span class="text-error" aria-hidden="true">*</span>
        </legend>
        <input
          v-model="code"
          v-bind="codeAttrs"
          :disabled="isSubmitting"
          class="input w-full"
          :class="{ 'input-error': errors.code }"
          placeholder="如：TC-001"
          type="text"
          maxlength="20"
          required
        />
        <span v-if="errors.code" class="text-xs text-error mt-1">{{ errors.code }}</span>
      </fieldset>

      <!-- 任务名称 -->
      <fieldset class="fieldset">
        <legend class="fieldset-legend">
          任务名称 <span class="text-error" aria-hidden="true">*</span>
        </legend>
        <input
          v-model="name"
          v-bind="nameAttrs"
          :disabled="isSubmitting"
          class="input w-full"
          :class="{ 'input-error': errors.name }"
          placeholder="输入任务名称"
          type="text"
        />
        <span v-if="errors.name" class="text-xs text-error mt-1">{{ errors.name }}</span>
      </fieldset>

      <!-- 关联区块（支持搜索的多选下拉） -->
      <fieldset class="fieldset">
        <legend class="fieldset-legend">关联区块</legend>
        <MultiSelect
          :model-value="blockIds ?? []"
          :options="blockOptions"
          placeholder="不关联（项目级）"
          :disabled="isSubmitting"
          aria-label="关联区块"
          @update:model-value="(v) => (blockIds = v.map(Number))"
        />
      </fieldset>

      <!-- 关联楼栋（单选下拉） -->
      <fieldset class="fieldset">
        <legend class="fieldset-legend">关联楼栋</legend>
        <select
          v-model="buildingId"
          v-bind="buildingIdAttrs"
          :disabled="isSubmitting"
          class="select w-full"
        >
          <option :value="null">不关联楼栋</option>
          <option v-for="b in sortedBuildings" :key="b.id" :value="b.id">{{ b.name }}</option>
        </select>
      </fieldset>

      <!-- 工序类别：Task.category 即工序概念，同类别的多栋楼共享工程量强度估计 -->
      <fieldset class="fieldset">
        <legend class="fieldset-legend">工序类别</legend>
        <input
          v-model="category"
          v-bind="categoryAttrs"
          :disabled="isSubmitting"
          class="input w-full"
          :class="{ 'input-error': errors.category }"
          placeholder="如：基础、主体、二次结构、装修"
          type="text"
          maxlength="50"
        />
        <span class="text-xs text-fg-subtle">同工序类别且填写工程量的楼栋共享强度估计</span>
        <span v-if="errors.category" class="text-xs text-error mt-1">{{ errors.category }}</span>
      </fieldset>

      <!-- 分阶段工程量 Q（m³/m²/延米）；留空时按关联楼栋建筑面积×含量系数折算 -->
      <fieldset class="fieldset">
        <legend class="fieldset-legend">分阶段工程量</legend>
        <label class="input w-full">
          <input
            :value="quantity ?? ''"
            v-bind="quantityAttrs"
            :disabled="isSubmitting"
            class="w-full"
            :class="{ 'input-error': errors.quantity }"
            min="0"
            placeholder="留空按楼栋面积折算"
            step="0.01"
            type="number"
            @input="(e) => (quantity = parseNullableNumber((e.target as HTMLInputElement).value))"
          />
          <span class="shrink-0 text-xs text-neutral-content">{{ quantityUnit || '单位' }}</span>
        </label>
        <span v-if="errors.quantity" class="text-xs text-error mt-1">{{ errors.quantity }}</span>
      </fieldset>

      <!-- 工程量单位 -->
      <fieldset class="fieldset">
        <legend class="fieldset-legend">工程量单位</legend>
        <input
          v-model="quantityUnit"
          v-bind="quantityUnitAttrs"
          :disabled="isSubmitting"
          class="input w-full"
          :class="{ 'input-error': errors.quantityUnit }"
          placeholder="如：m³、m²、延米"
          type="text"
          maxlength="20"
        />
        <span v-if="errors.quantityUnit" class="text-xs text-error mt-1">
          {{ errors.quantityUnit }}
        </span>
      </fieldset>

      <!-- 每平米含量系数 α：工程量 = 建筑面积 × 系数 -->
      <fieldset class="fieldset">
        <legend class="fieldset-legend">每平米含量系数</legend>
        <input
          :value="areaFactor ?? ''"
          v-bind="areaFactorAttrs"
          :disabled="isSubmitting"
          class="input w-full"
          :class="{ 'input-error': errors.areaFactor }"
          min="0"
          placeholder="1（留空按 1 计）"
          step="0.01"
          type="number"
          @input="(e) => (areaFactor = parseNullableNumber((e.target as HTMLInputElement).value))"
        />
        <span class="text-xs text-fg-subtle">未填工程量时：工程量 = 楼栋建筑面积 × 系数</span>
        <span v-if="errors.areaFactor" class="text-xs text-error mt-1">
          {{ errors.areaFactor }}
        </span>
      </fieldset>

      <!-- 工期 -->
      <fieldset class="fieldset">
        <legend class="fieldset-legend">
          工期 <span class="text-error" aria-hidden="true">*</span>
        </legend>
        <label class="input w-full">
          <input
            v-model.number="duration"
            v-bind="durationAttrs"
            :disabled="isSubmitting"
            class="w-full"
            :class="{ 'input-error': errors.duration }"
            min="0.5"
            placeholder="0.5"
            step="0.5"
            type="number"
          />
          <span>天</span>
        </label>
        <span v-if="errors.duration" class="text-xs text-error mt-1">{{ errors.duration }}</span>
      </fieldset>

      <!-- 完成度 -->
      <fieldset class="fieldset">
        <legend class="fieldset-legend">完成度（0-1）</legend>
        <label class="input w-full">
          <input
            v-model.number="completed"
            v-bind="completedAttrs"
            :disabled="isSubmitting"
            class="w-full"
            :class="{ 'input-error': errors.completed }"
            max="1"
            min="0"
            placeholder="0"
            step="0.01"
            type="number"
          />
          <span>{{ Math.round((completed || 0) * 100) }}%</span>
        </label>
        <span v-if="errors.completed" class="text-xs text-error mt-1">{{ errors.completed }}</span>
      </fieldset>

      <!-- 关联标签（支持搜索的多选下拉） -->
      <fieldset class="fieldset">
        <legend class="fieldset-legend">关联标签</legend>
        <MultiSelect
          v-model="checkedTagIds"
          :options="tagOptions"
          placeholder="不关联标签"
          :disabled="isSubmitting"
          aria-label="关联标签"
        />
      </fieldset>

      <!-- 任务描述（独占一行） -->
      <fieldset class="fieldset col-span-2">
        <legend class="fieldset-legend">任务描述</legend>
        <textarea
          v-model="description"
          v-bind="descriptionAttrs"
          :disabled="isSubmitting"
          class="textarea w-full"
          placeholder="输入任务描述（可选）"
          rows="3"
        />
      </fieldset>
    </div>

    <!-- 验收窗口：不参与多目标优化、由外部日历决定的工序 -->
    <fieldset class="fieldset rounded-field border border-base-content/10 p-3">
      <label class="fieldset-label flex items-center gap-2 cursor-pointer select-none">
        <input
          v-model="windowEnabled"
          type="checkbox"
          class="checkbox checkbox-sm"
          :disabled="isSubmitting"
        />
        <span class="material-symbols-outlined icon-sm text-info">event_upcoming</span>
        不参与多目标优化，由外部决定的工序，比如验收
      </label>

      <template v-if="windowEnabled">
        <div class="mt-2 space-y-2">
          <div v-for="(day, index) in windowDayRows" :key="index" class="flex items-end gap-2">
            <div class="fieldset flex-1">
              <label class="fieldset-label">验收窗口日（项目第几天）</label>
              <label class="input flex items-center gap-2">
                <span class="material-symbols-outlined icon-sm text-info/70">event</span>
                <input
                  :value="day ?? ''"
                  :disabled="isSubmitting"
                  class="w-full bg-transparent outline-none"
                  type="number"
                  min="1"
                  step="1"
                  placeholder="如 400"
                  @input="setWindowDay(index, $event)"
                />
                <span>天</span>
              </label>
            </div>
            <button
              type="button"
              class="btn btn-ghost btn-sm"
              :disabled="isSubmitting"
              aria-label="删除该窗口日"
              @click="removeWindowRow(index)"
            >
              <span class="material-symbols-outlined icon-sm">delete</span>
            </button>
          </div>

          <button
            type="button"
            class="btn btn-ghost btn-sm"
            :disabled="isSubmitting"
            @click="addWindowRow"
          >
            <span class="material-symbols-outlined icon-sm">add</span>
            添加窗口日
          </button>

          <p class="text-xs text-fg-muted">
            多个窗口按从早到晚录入：开始时间取依赖推导后首个不早于它的窗口日，且该工序不参与加速与开始偏移。
          </p>
          <p v-if="windowInvalid" class="text-xs text-error" role="alert">
            请至少填写一个 ≥1 的整数窗口日
          </p>
        </div>
      </template>
    </fieldset>

    <!-- 错误提示 -->
    <div v-if="error" class="alert alert-error alert-sm">
      <span class="material-symbols-outlined icon-sm">error</span>
      <span class="text-sm">{{ error }}</span>
    </div>

    <!-- 操作按钮 -->
    <div class="modal-action">
      <button :disabled="isSubmitting" class="btn btn-ghost" type="button" @click="handleCancel">
        取消
      </button>
      <button
        :disabled="isSubmitting || !meta.valid || windowInvalid"
        class="btn btn-primary"
        type="submit"
      >
        <span v-if="isSubmitting" class="loading loading-spinner loading-xs"></span>
        <span>{{ mode === 'edit' ? '保存' : '创建' }}</span>
      </button>
    </div>
  </form>
</template>

<style scoped>
/* 弹窗内文本框 / 下拉框 / 多行输入统一白底 */
.task-form :deep(.input),
.task-form :deep(.select),
.task-form :deep(.textarea) {
  background-color: #ffffff;
}
</style>
