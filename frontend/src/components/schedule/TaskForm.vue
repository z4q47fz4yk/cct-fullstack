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
    }
  },
  { immediate: true },
)

// 提交处理
const onSubmit = handleSubmit((values) => {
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
    emit('submit', updateData, checkedTagIds.value.map(Number))
  } else {
    emit(
      'submit',
      {
        ...values,
        category: values.category ?? '',
        buildingId: values.buildingId ?? null,
        blockIds: normalizedBlockIds,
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

      <!-- 类别 -->
      <fieldset class="fieldset">
        <legend class="fieldset-legend">类别</legend>
        <input
          v-model="category"
          v-bind="categoryAttrs"
          :disabled="isSubmitting"
          class="input w-full"
          :class="{ 'input-error': errors.category }"
          placeholder="如：土建、安装、装饰"
          type="text"
          maxlength="50"
        />
        <span v-if="errors.category" class="text-xs text-error mt-1">{{ errors.category }}</span>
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
      <button :disabled="isSubmitting || !meta.valid" class="btn btn-primary" type="submit">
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
