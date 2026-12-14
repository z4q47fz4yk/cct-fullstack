<script setup lang="ts">
/**
 * MultiSelect - 支持搜索的多选下拉框
 *
 * - 触发框展示已选摘要；下拉内顶部「已选 N 项 + 清空」与搜索过滤；
 * - 选项支持可选 group 分组标题；已选项以可移除 chips 展示；
 * - 点外部 / Esc 收起。
 */
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { onClickOutside } from '@vueuse/core'

export interface MultiSelectOption {
  value: number | string
  label: string
  group?: string
}

const model = defineModel<Array<number | string>>({ default: () => [] })
const {
  options,
  placeholder = '请选择',
  disabled = false,
  ariaLabel = '多选',
} = defineProps<{
  options: MultiSelectOption[]
  placeholder?: string
  disabled?: boolean
  ariaLabel?: string
}>()

const open = ref(false)
const keyword = ref('')
const rootEl = ref<HTMLElement | null>(null)
onClickOutside(rootEl, () => (open.value = false))

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape') open.value = false
}
watch(open, (isOpen) => {
  if (!isOpen) keyword.value = ''
  if (isOpen) window.addEventListener('keydown', onKeydown)
  else window.removeEventListener('keydown', onKeydown)
})
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))

const selectedSet = computed(() => new Set(model.value))
const selectedOptions = computed(() =>
  options.filter((o) => selectedSet.value.has(o.value)),
)
const summary = computed(() =>
  selectedOptions.value.length > 0
    ? selectedOptions.value.map((o) => o.label).join('、')
    : placeholder,
)

const filteredOptions = computed(() => {
  const kw = keyword.value.trim().toLowerCase()
  if (!kw) return options
  return options.filter((o) => o.label.toLowerCase().includes(kw))
})

/** 按 group 归类（无 group 的选项归入空标题组，保持原顺序） */
const groupedOptions = computed(() => {
  const groups = new Map<string, MultiSelectOption[]>()
  for (const opt of filteredOptions.value) {
    const g = opt.group ?? ''
    if (!groups.has(g)) groups.set(g, [])
    groups.get(g)!.push(opt)
  }
  return Array.from(groups.entries()).map(([label, items]) => ({ label, items }))
})

function toggle(value: number | string) {
  const next = new Set(model.value)
  if (next.has(value)) next.delete(value)
  else next.add(value)
  model.value = Array.from(next)
}

function remove(value: number | string) {
  model.value = model.value.filter((v) => v !== value)
}

function clearAll() {
  model.value = []
}
</script>

<template>
  <div ref="rootEl" class="multi-select relative">
    <button
      type="button"
      class="select w-full flex items-center justify-between gap-2 text-left"
      :disabled="disabled"
      :aria-expanded="open"
      aria-haspopup="listbox"
      :aria-label="ariaLabel"
      @click="open = !open"
    >
      <span class="truncate" :class="{ 'text-base-content/40': selectedOptions.length === 0 }">
        {{ summary }}
      </span>
      <span class="material-symbols-outlined icon-sm shrink-0 opacity-60">arrow_drop_down</span>
    </button>

    <div
      v-show="open"
      class="absolute left-0 right-0 top-[calc(100%+0.25rem)] z-50 rounded-box bg-base-200 border border-base-content/10 shadow-xl overflow-hidden"
    >
      <div class="flex items-center justify-between px-3 py-2 border-b border-base-content/10 text-xs">
        <span class="text-fg-muted">已选 {{ selectedOptions.length }} 项</span>
        <button
          v-if="selectedOptions.length > 0"
          type="button"
          class="action-text"
          @click="clearAll"
        >
          清空
        </button>
      </div>
      <div class="p-2 border-b border-base-content/10">
        <label class="input input-sm flex items-center gap-1.5 w-full">
          <span class="material-symbols-outlined icon-xs opacity-50">search</span>
          <input
            v-model="keyword"
            type="text"
            class="grow min-w-0 bg-transparent outline-none"
            placeholder="搜索…"
            :aria-label="`搜索${ariaLabel}`"
          />
        </label>
      </div>
      <ul class="max-h-52 overflow-y-auto p-1" role="listbox" aria-multiselectable="true">
        <li v-if="filteredOptions.length === 0" class="px-3 py-4 text-center text-xs text-fg-subtle">
          无匹配选项
        </li>
        <template v-for="group in groupedOptions" :key="group.label || '__ungrouped'">
          <li v-if="group.label" class="px-2.5 pt-2 pb-1 text-[10px] font-medium text-fg-subtle">
            {{ group.label }}
          </li>
          <li v-for="opt in group.items" :key="opt.value">
            <label
              class="flex items-center gap-2.5 px-2.5 py-2 rounded-md cursor-pointer hover:bg-base-300/50 transition-colors"
            >
              <input
                type="checkbox"
                class="checkbox checkbox-sm shrink-0"
                :checked="selectedSet.has(opt.value)"
                @change="toggle(opt.value)"
              />
              <span class="text-sm flex-1 truncate" :title="opt.label">{{ opt.label }}</span>
            </label>
          </li>
        </template>
      </ul>
    </div>

    <div v-if="selectedOptions.length > 0" class="flex flex-wrap gap-1.5 mt-1.5">
      <span v-for="opt in selectedOptions" :key="opt.value" class="badge badge-primary badge-sm gap-1">
        {{ opt.label }}
        <button
          type="button"
          class="material-symbols-outlined icon-xs cursor-pointer hover:text-error"
          :aria-label="`移除 ${opt.label}`"
          :disabled="disabled"
          @click="remove(opt.value)"
        >
          close
        </button>
      </span>
    </div>
  </div>
</template>
