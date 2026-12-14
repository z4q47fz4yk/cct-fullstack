<script setup lang="ts">
/**
 * DatePicker - 轻量日期选择器（支持手动输入 YYYY-MM-DD + 弹层日历选择 + 清空）
 *
 * 不依赖第三方日期库；弹层 Teleport 到 body 避免被卡片 overflow 裁剪。
 * modelValue 为 ISO 日期串（YYYY-MM-DD），空字符串表示未选择。
 */
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { onClickOutside } from '@vueuse/core'

const model = defineModel<string>({ default: '' })
const { disabled = false, placeholder = 'YYYY-MM-DD', ariaLabel = '选择日期' } = defineProps<{
  disabled?: boolean
  placeholder?: string
  ariaLabel?: string
}>()

const wrapperEl = ref<HTMLElement | null>(null)
const panelEl = ref<HTMLElement | null>(null)
const open = ref(false)
const draft = ref(model.value)
const panelStyle = ref<{ top: string; left: string }>({ top: '0px', left: '0px' })

const ISO_RE = /^\d{4}-\d{2}-\d{2}$/
function isValidIso(s: string): boolean {
  if (!ISO_RE.test(s)) return false
  const d = new Date(`${s}T00:00:00`)
  return !Number.isNaN(d.getTime()) && toIso(d) === s
}

function toIso(d: Date): string {
  const y = d.getFullYear()
  const m = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  return `${y}-${m}-${day}`
}

const todayIso = toIso(new Date())

// 日历当前展示月份（默认选中日或今天所在月）
const viewYear = ref(new Date().getFullYear())
const viewMonth = ref(new Date().getMonth()) // 0-based

function syncViewTo(dateStr: string) {
  const base = isValidIso(dateStr) ? new Date(`${dateStr}T00:00:00`) : new Date()
  viewYear.value = base.getFullYear()
  viewMonth.value = base.getMonth()
}

watch(model, (v) => {
  draft.value = v
  if (open.value) syncViewTo(v)
})

const invalidDraft = computed(() => draft.value.trim() !== '' && !isValidIso(draft.value.trim()))

function commitDraft() {
  const v = draft.value.trim()
  if (v === '') {
    model.value = ''
    return
  }
  if (isValidIso(v)) {
    model.value = v
    draft.value = v
  } else {
    // 非法输入回退为当前值
    draft.value = model.value
  }
}

const WEEKDAYS = ['一', '二', '三', '四', '五', '六', '日']
interface DayCell {
  iso: string
  day: number
  inMonth: boolean
}

const calendarCells = computed<DayCell[]>(() => {
  const first = new Date(viewYear.value, viewMonth.value, 1)
  // 周一为一周起始
  const offset = (first.getDay() + 6) % 7
  const start = new Date(viewYear.value, viewMonth.value, 1 - offset)
  const cells: DayCell[] = []
  for (let i = 0; i < 42; i++) {
    const d = new Date(start.getFullYear(), start.getMonth(), start.getDate() + i)
    cells.push({
      iso: toIso(d),
      day: d.getDate(),
      inMonth: d.getMonth() === viewMonth.value,
    })
  }
  return cells
})

const monthTitle = computed(() => `${viewYear.value} 年 ${viewMonth.value + 1} 月`)

function shiftMonth(delta: number) {
  const d = new Date(viewYear.value, viewMonth.value + delta, 1)
  viewYear.value = d.getFullYear()
  viewMonth.value = d.getMonth()
}

function pickDay(iso: string) {
  model.value = iso
  draft.value = iso
  closePanel(false)
}

function clearDate() {
  model.value = ''
  draft.value = ''
  closePanel(false)
}

function pickToday() {
  pickDay(todayIso)
}

async function positionPanel() {
  const trigger = wrapperEl.value
  const panel = panelEl.value
  if (!trigger || !panel) return
  const t = trigger.getBoundingClientRect()
  const p = panel.getBoundingClientRect()
  const margin = 8
  let top = t.bottom + 6
  if (top + p.height > window.innerHeight - margin && t.top - 6 - p.height > margin) {
    top = t.top - 6 - p.height
  }
  const left = Math.min(Math.max(t.left, margin), Math.max(margin, window.innerWidth - p.width - margin))
  panelStyle.value = { top: `${top}px`, left: `${left}px` }
}

function togglePanel() {
  if (disabled) return
  open.value = !open.value
}

function closePanel(refocus = false) {
  if (!open.value) return
  open.value = false
  commitDraft()
  if (refocus) wrapperEl.value?.querySelector('input')?.focus()
}

watch(open, async (isOpen) => {
  if (isOpen) {
    syncViewTo(draft.value || model.value)
    await nextTick()
    await positionPanel()
  }
})

onClickOutside(
  wrapperEl,
  (e) => {
    if (panelEl.value?.contains(e.target as Node)) return
    closePanel(false)
  },
)

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape' && open.value) {
    e.preventDefault()
    closePanel(true)
  }
}

function onWindowScroll(e: Event) {
  if (open.value && !panelEl.value?.contains(e.target as Node)) closePanel(false)
}

function onWindowResize() {
  closePanel(false)
}

watch(open, (isOpen) => {
  if (isOpen) {
    window.addEventListener('keydown', onKeydown)
    window.addEventListener('scroll', onWindowScroll, { capture: true })
    window.addEventListener('resize', onWindowResize)
  } else {
    window.removeEventListener('keydown', onKeydown)
    window.removeEventListener('scroll', onWindowScroll, { capture: true })
    window.removeEventListener('resize', onWindowResize)
  }
})

onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown)
  window.removeEventListener('scroll', onWindowScroll, { capture: true })
  window.removeEventListener('resize', onWindowResize)
})
</script>

<template>
  <div ref="wrapperEl" class="date-picker relative">
    <label
      class="input flex items-center gap-1.5 w-full"
      :class="{ 'border-error': invalidDraft }"
      title="支持输入 YYYY-MM-DD 或点击右侧日历选择；留空表示全部日期"
    >
      <input
        v-model="draft"
        type="text"
        inputmode="numeric"
        class="w-full min-w-0 bg-transparent outline-none font-num"
        :placeholder="placeholder"
        :aria-label="ariaLabel"
        :disabled="disabled"
        @blur="commitDraft"
        @keydown.enter.prevent="commitDraft"
      />
      <button
        v-if="model"
        type="button"
        class="material-symbols-outlined icon-xs cursor-pointer hover:text-error shrink-0 text-fg-subtle"
        aria-label="清除日期"
        :disabled="disabled"
        @click.stop="clearDate"
      >
        close
      </button>
      <button
        type="button"
        class="material-symbols-outlined icon-sm cursor-pointer hover:text-primary shrink-0 text-fg-muted"
        aria-label="打开日历"
        :disabled="disabled"
        @click.stop="togglePanel"
      >
        calendar_month
      </button>
    </label>

    <Teleport to="body">
      <div
        v-if="open"
        ref="panelEl"
        class="fixed z-[70] w-68 rounded-box bg-base-200 border border-base-content/10 shadow-xl p-3 select-none"
        :style="panelStyle"
        role="dialog"
        aria-label="日期选择"
      >
        <!-- 月份切换 -->
        <div class="flex items-center justify-between mb-2">
          <button type="button" class="btn btn-ghost btn-xs btn-square" aria-label="上一月" @click="shiftMonth(-1)">
            <span class="material-symbols-outlined icon-sm">chevron_left</span>
          </button>
          <span class="text-sm font-semibold text-base-content">{{ monthTitle }}</span>
          <button type="button" class="btn btn-ghost btn-xs btn-square" aria-label="下一月" @click="shiftMonth(1)">
            <span class="material-symbols-outlined icon-sm">chevron_right</span>
          </button>
        </div>

        <!-- 星期表头 -->
        <div class="grid grid-cols-7 text-center text-[11px] text-fg-subtle mb-1">
          <span v-for="w in WEEKDAYS" :key="w">{{ w }}</span>
        </div>

        <!-- 日期网格 -->
        <div class="grid grid-cols-7 gap-y-0.5">
          <button
            v-for="cell in calendarCells"
            :key="cell.iso"
            type="button"
            class="day-cell"
            :class="{
              'out-month': !cell.inMonth,
              selected: cell.iso === model,
              today: cell.iso === todayIso && cell.iso !== model,
            }"
            @click="pickDay(cell.iso)"
          >
            {{ cell.day }}
          </button>
        </div>

        <!-- 底部快捷操作 -->
        <div class="flex items-center justify-between mt-2 pt-2 border-t border-base-content/10 text-xs">
          <button type="button" class="action-text" @click="clearDate">清空（全部）</button>
          <button type="button" class="action-text" @click="pickToday">今天</button>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.date-picker {
  height: 2.25rem;
}
.day-cell {
  height: 1.875rem;
  border-radius: 0.375rem;
  font-size: 0.75rem;
  font-variant-numeric: tabular-nums;
  color: var(--color-base-content);
  cursor: pointer;
  transition: background-color 0.12s, color 0.12s;
}
.day-cell:hover {
  background: color-mix(in oklch, var(--color-primary) 14%, transparent);
}
.day-cell.out-month {
  color: var(--color-fg-subtle);
  opacity: 0.5;
}
.day-cell.today {
  box-shadow: inset 0 0 0 1px var(--color-primary);
  color: var(--color-primary);
}
.day-cell.selected {
  background: var(--color-primary);
  color: var(--color-primary-content);
  font-weight: 600;
}
</style>
