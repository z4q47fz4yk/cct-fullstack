<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useProjectContext } from '@/composables/useProjectContext'
import { useStructureApi } from '@/composables/useStructureApi'
import { useConfirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'
import { formatHttpError } from '@/utils/error'
import { fmtNumber } from '@/utils/format'
import BaseModal from '@/components/ui/BaseModal.vue'
import TableEmptyState from '@/components/common/TableEmptyState.vue'
import PaginationBar from '@/components/common/PaginationBar.vue'
import type { BlockResp } from '@/client/types.gen'

/**
 * 区块信息面板：项目信息页「区块信息」页签。
 * 区块即施工分区（分区A / 分区B 等），字段：分区编号、负责人、
 * 占地面积、地上/地下建筑面积、计划开始/完成日期。
 */

const {
  blocks,
  isLoadingBlocks,
  createBlock,
  updateBlock,
  deleteBlock,
  isSubmitting,
} = useStructureApi()
const { currentProjectId } = useProjectContext()
const { confirmDanger } = useConfirm()
const { notifySuccess } = useToast()

/** 总建筑面积 = 地上 + 地下（自动汇总，与项目概况口径一致） */
function totalArea(b: BlockResp): number | null {
  const u = b.undergroundBuildingArea ?? 0
  const a = b.abovegroundBuildingArea ?? 0
  return u + a > 0 ? u + a : null
}

function fmtArea(v: number | null | undefined): string {
  return v != null ? fmtNumber(v, 2) : ''
}

// ─── 分页（客户端） ───────────────────────────────────────
const currentPage = ref(1)
const pageSize = ref(10)
const pagedBlocks = computed(() => {
  const start = (currentPage.value - 1) * pageSize.value
  return blocks.value.slice(start, start + pageSize.value)
})
watch([() => blocks.value.length, pageSize], () => {
  const pages = Math.max(1, Math.ceil(blocks.value.length / pageSize.value))
  if (currentPage.value > pages) currentPage.value = pages
})

// 可空数字输入：空字符串归一为 null（HTML number input 没有原生的 null 表达）
function parseNullableNumber(raw: string): number | null {
  const trimmed = raw.trim()
  if (trimmed === '') return null
  const n = Number(trimmed)
  return Number.isNaN(n) ? null : n
}

// ─── 表单弹窗 ─────────────────────────────────────────────

const showForm = ref(false)
const editingBlock = ref<BlockResp | null>(null)
const formName = ref('')
const formCode = ref('')
const formLandArea = ref<number | null>(null)
const formAbovegroundArea = ref<number | null>(null)
const formUndergroundArea = ref<number | null>(null)
const formAbovegroundWorkload = ref<number | null>(null)
const formUndergroundWorkload = ref<number | null>(null)
const formError = ref('')

/** 表单内自动汇总的总建筑面积 */
const formTotalArea = computed(() => {
  const sum = (formAbovegroundArea.value ?? 0) + (formUndergroundArea.value ?? 0)
  return sum > 0 ? sum : null
})

function openCreate() {
  editingBlock.value = null
  formName.value = ''
  formCode.value = ''
  formLandArea.value = null
  formAbovegroundArea.value = null
  formUndergroundArea.value = null
  formAbovegroundWorkload.value = null
  formUndergroundWorkload.value = null
  formError.value = ''
  showForm.value = true
}

function openEdit(block: BlockResp) {
  editingBlock.value = block
  formName.value = block.name
  formCode.value = block.code ?? ''
  formLandArea.value = block.landArea ?? null
  formAbovegroundArea.value = block.abovegroundBuildingArea ?? null
  formUndergroundArea.value = block.undergroundBuildingArea ?? null
  formAbovegroundWorkload.value = block.abovegroundWorkload ?? null
  formUndergroundWorkload.value = block.undergroundWorkload ?? null
  formError.value = ''
  showForm.value = true
}

async function handleFormSubmit() {
  const name = formName.value.trim()
  if (!name) {
    formError.value = '请输入区块名称'
    return
  }
  formError.value = ''
  const body = {
    name,
    code: formCode.value.trim() || null,
    landArea: formLandArea.value,
    abovegroundBuildingArea: formAbovegroundArea.value,
    undergroundBuildingArea: formUndergroundArea.value,
    abovegroundWorkload: formAbovegroundWorkload.value,
    undergroundWorkload: formUndergroundWorkload.value,
  }
  try {
    if (editingBlock.value) {
      await updateBlock({
        path: { project_id: currentProjectId.value!, id: editingBlock.value.id },
        body,
      })
      notifySuccess('区块已更新')
    } else {
      await createBlock({ path: { project_id: currentProjectId.value! }, body })
      notifySuccess('区块已创建')
    }
    showForm.value = false
  } catch (e) {
    formError.value = formatHttpError(e, '保存失败，请重试')
  }
}

async function handleDelete(block: BlockResp) {
  const { confirmed } = await confirmDanger(
    `确定要删除区块「${block.name}」吗？关联的楼栋与工序将解除关联（不会被删除）。`,
  )
  if (!confirmed) return
  try {
    await deleteBlock({ path: { project_id: currentProjectId.value!, id: block.id } })
    notifySuccess('区块已删除')
  } catch (e) {
    console.error('Delete block failed:', e)
  }
}
</script>

<template>
  <section class="panel p-0" aria-labelledby="block-info-title">
    <div class="card-head">
      <h2 id="block-info-title" class="section-title m-0">
        区块信息
        <span class="text-xs font-num text-fg-muted font-normal">{{ blocks.length }}</span>
      </h2>
      <div class="toolbar">
        <button class="btn btn-primary gap-1" :disabled="isLoadingBlocks" @click="openCreate">
          <span class="material-symbols-outlined icon-sm">add</span>
          新建区块
        </button>
      </div>
    </div>
    <div class="overflow-x-auto">
      <table class="table">
        <thead>
          <tr>
            <th class="w-24">编号</th>
            <th>区块名称</th>
            <th class="table-num">占地面积（m²）</th>
            <th class="table-num">总建筑面积（m²）</th>
            <th class="table-num">地上工程量（㎡）</th>
            <th class="table-num">地下工程量（㎡）</th>
            <th class="w-[120px] text-center">操作</th>
          </tr>
        </thead>
        <tbody>
          <template v-if="!isLoadingBlocks && pagedBlocks.length > 0">
            <tr v-for="block in pagedBlocks" :key="block.id" class="hover:bg-base-300/30">
              <td class="text-fg-muted">{{ block.code || '' }}</td>
              <td>
                <span class="font-medium text-base-content">{{ block.name }}</span>
              </td>
              <td class="table-num">
                <span class="font-num">{{ fmtArea(block.landArea) }}</span>
              </td>
              <td class="table-num">
                <span class="font-num">{{ fmtArea(totalArea(block)) }}</span>
              </td>
              <td class="table-num">
                <span class="font-num">{{ fmtArea(block.abovegroundWorkload) }}</span>
              </td>
              <td class="table-num">
                <span class="font-num">{{ fmtArea(block.undergroundWorkload) }}</span>
              </td>
              <td>
                <div class="flex items-center justify-center gap-1">
                  <button type="button" class="action-text" title="编辑区块" @click="openEdit(block)">
                    编辑
                  </button>
                  <button
                    type="button"
                    class="action-text action-delete"
                    title="删除区块"
                    @click="handleDelete(block)"
                  >
                    删除
                  </button>
                </div>
              </td>
            </tr>
          </template>
          <tr v-else-if="isLoadingBlocks">
            <td colspan="7" class="text-center py-10">
              <span class="loading loading-spinner loading-md text-primary" />
            </td>
          </tr>
          <TableEmptyState
            v-else
            :colspan="7"
            title="暂无区块"
            description="点击右上角「新建区块」创建第一个施工分区（如 分区A）"
            icon="grid_view"
          />
        </tbody>
      </table>
    </div>
    <div v-if="blocks.length > 0" class="border-t border-base-content/5">
      <PaginationBar v-model:current="currentPage" v-model:page-size="pageSize" :total="blocks.length" />
    </div>

    <!-- 新建/编辑区块弹窗（施工分区字段） -->
    <BaseModal
      v-model:open="showForm"
      :title="editingBlock ? '编辑区块' : '新建区块'"
      class="max-w-2xl"
      @close="showForm = false"
    >
      <form class="space-y-4" @submit.prevent="handleFormSubmit">
        <div class="grid grid-cols-1 gap-4 md:grid-cols-2">
          <div class="fieldset">
            <label class="fieldset-label">
              区块名称 <span class="text-error" aria-hidden="true">*</span>
            </label>
            <input v-model="formName" class="input w-full" placeholder="如：分区A / 分区B" type="text" />
          </div>

          <div class="fieldset">
            <label class="fieldset-label">分区编号</label>
            <input v-model="formCode" class="input w-full" placeholder="如：A区" type="text" />
          </div>

          <div class="fieldset">
            <label class="fieldset-label">占地面积（m²）</label>
            <label class="input flex w-full items-center gap-2">
              <input
                :value="formLandArea ?? ''"
                class="w-full bg-transparent outline-none"
                type="number"
                min="0"
                step="0.01"
                placeholder="0"
                @input="
                  (e) => (formLandArea = parseNullableNumber((e.target as HTMLInputElement).value))
                "
              />
              <span class="shrink-0 text-sm text-fg-muted">m²</span>
            </label>
          </div>

          <div class="fieldset">
            <label class="fieldset-label">地上建筑面积（m²）</label>
            <label class="input flex w-full items-center gap-2">
              <input
                :value="formAbovegroundArea ?? ''"
                class="w-full bg-transparent outline-none"
                type="number"
                min="0"
                step="0.01"
                placeholder="0"
                @input="
                  (e) =>
                    (formAbovegroundArea = parseNullableNumber((e.target as HTMLInputElement).value))
                "
              />
              <span class="shrink-0 text-sm text-fg-muted">m²</span>
            </label>
          </div>

          <div class="fieldset">
            <label class="fieldset-label">地下建筑面积（m²）</label>
            <label class="input flex w-full items-center gap-2">
              <input
                :value="formUndergroundArea ?? ''"
                class="w-full bg-transparent outline-none"
                type="number"
                min="0"
                step="0.01"
                placeholder="0"
                @input="
                  (e) =>
                    (formUndergroundArea = parseNullableNumber((e.target as HTMLInputElement).value))
                "
              />
              <span class="shrink-0 text-sm text-fg-muted">m²</span>
            </label>
          </div>

          <div class="fieldset">
            <label class="fieldset-label">总建筑面积（m²）</label>
            <div class="input flex w-full items-center gap-2 bg-base-content/5" aria-live="polite">
              <span class="flex-1 text-base-content">
                {{ formTotalArea != null ? fmtNumber(formTotalArea, 2) : '' }}
              </span>
              <span class="shrink-0 text-sm text-fg-muted">m²</span>
            </div>
          </div>

          <div class="fieldset">
            <label class="fieldset-label">地上工程量（㎡）</label>
            <label class="input flex w-full items-center gap-2">
              <input
                :value="formAbovegroundWorkload ?? ''"
                class="w-full bg-transparent outline-none"
                type="number"
                min="0"
                step="0.01"
                placeholder="0"
                @input="
                  (e) =>
                    (formAbovegroundWorkload = parseNullableNumber(
                      (e.target as HTMLInputElement).value,
                    ))
                "
              />
              <span class="shrink-0 text-sm text-fg-muted">㎡</span>
            </label>
          </div>

          <div class="fieldset">
            <label class="fieldset-label">地下工程量（㎡）</label>
            <label class="input flex w-full items-center gap-2">
              <input
                :value="formUndergroundWorkload ?? ''"
                class="w-full bg-transparent outline-none"
                type="number"
                min="0"
                step="0.01"
                placeholder="0"
                @input="
                  (e) =>
                    (formUndergroundWorkload = parseNullableNumber(
                      (e.target as HTMLInputElement).value,
                    ))
                "
              />
              <span class="shrink-0 text-sm text-fg-muted">㎡</span>
            </label>
          </div>
        </div>

        <div v-if="formError" class="alert alert-error alert-sm">
          <span class="material-symbols-outlined icon-sm">error</span>
          <span class="text-sm">{{ formError }}</span>
        </div>
        <div class="modal-action">
          <button class="btn btn-ghost" type="button" @click="showForm = false">取消</button>
          <button class="btn btn-primary" type="submit" :disabled="isSubmitting">
            <span v-if="isSubmitting" class="loading loading-spinner loading-xs"></span>
            {{ editingBlock ? '保存' : '创建' }}
          </button>
        </div>
      </form>
    </BaseModal>
  </section>
</template>
