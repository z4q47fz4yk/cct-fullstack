<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useQuery } from '@pinia/colada'
import { useTagApi, useTagGroups, useTagResources } from '@/composables/useTagApi'
import { useProjectContext } from '@/composables/useProjectContext'
import { useConfirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'
import { formatHttpError } from '@/utils/error'
import BaseModal from '@/components/ui/BaseModal.vue'
import { getTagQuery } from '@/client/@pinia/colada.gen'
import type { TagGroupResp, TagResp } from '@/client/types.gen'
import type { ResourceCategory } from '@/types/resource'
import { categoryConfigMap } from '@/types/resource'
import { UNGROUPED_LABEL, filterTags } from '@/utils/tagGroup'
import ErrorState from '@/components/common/ErrorState.vue'
import PageHead from '@/components/common/PageHead.vue'
import PaginationBar from '@/components/common/PaginationBar.vue'
import TableEmptyState from '@/components/common/TableEmptyState.vue'
import { fmtNumber } from '@/utils/format'

definePage({
  meta: {
    title: '碳排放标签',
    description: '扁平标签 + 展示分组管理，标签名称项目内唯一',
    icon: 'label',
    showInNav: true,
    parentName: '/project/[projectId]/settings',
    navOrder: 7,
  },
})

const { tags, isLoading, error, refresh, createTag, updateTag, deleteTag, isSubmitting } =
  useTagApi()
const { groups, refresh: refreshGroups } = useTagGroups()
const { currentProjectId } = useProjectContext()
const { confirmDanger } = useConfirm()
const { notifySuccess, notifyWarning } = useToast()

// ─── 左侧：分组列表 ────────────────────────────────────────

const selectedGroup = ref<string | null>(null)

watch(
  () => groups.value,
  (list) => {
    if (selectedGroup.value !== null && !list.some((g) => g.group === selectedGroup.value)) {
      selectedGroup.value = null // 未知分组 → 全部
    }
  },
  { immediate: true },
)

const visibleTags = computed<TagResp[]>(() => {
  const base = tags.value
  if (selectedGroup.value === null) return filterTags(base, searchQuery.value)
  return filterTags(
    base.filter((t) => (t.group ?? '') === selectedGroup.value),
    searchQuery.value,
  )
})

// ─── 右侧选中标签 ───────────────────────────────────────────

const selectedId = ref<number | null>(null)

const selectedTag = computed<TagResp | null>(
  () => tags.value.find((t) => t.id === selectedId.value) ?? null,
)

const { state: tagDetailState } = useQuery(() => ({
  ...getTagQuery({
    path: { project_id: currentProjectId.value!, id: selectedId.value! },
  }),
  enabled: selectedId.value !== null,
}))
const tagDetail = computed(() => tagDetailState.value?.data)

// 关联资源（分页）
const resPage = ref(1)
const resPageSize = ref(10)
const {
  resources,
  totalCount,
  isLoading: resLoading,
} = useTagResources(selectedId, resPage, resPageSize)
watch(selectedId, () => {
  resPage.value = 1
})

const createdDate = computed(() => tagDetail.value?.createdAt?.slice(0, 10) ?? '—')

// ─── 搜索 ──────────────────────────────────────────────────
const searchQuery = ref('')

// 标签列表分页（客户端）；搜索 / 分组切换回到第一页
const tagPage = ref(1)
const tagPageSize = ref(10)
const pagedTags = computed<TagResp[]>(() => {
  const start = (tagPage.value - 1) * tagPageSize.value
  return visibleTags.value.slice(start, start + tagPageSize.value)
})
watch([visibleTags, tagPageSize], () => {
  const pages = Math.max(1, Math.ceil(visibleTags.value.length / tagPageSize.value))
  if (tagPage.value > pages) tagPage.value = pages
})
watch([searchQuery, selectedGroup], () => {
  tagPage.value = 1
})

// ─── 表单弹窗 ──────────────────────────────────────────────
const showForm = ref(false)
const editingTag = ref<TagResp | null>(null)
const formName = ref('')
const formGroup = ref('')
const formDescription = ref('')
const formError = ref('')

const groupSuggestions = computed(() => {
  const set = new Set(groups.value.map((g) => g.group).filter((g) => g !== ''))
  for (const t of tags.value) if (t.group) set.add(t.group)
  return [...set]
})

function openCreate(group = '') {
  editingTag.value = null
  formName.value = ''
  formGroup.value = group
  formDescription.value = ''
  formError.value = ''
  showForm.value = true
}

function openEdit(tag: TagResp) {
  if (tag.isDefault) {
    notifyWarning('默认标签由系统生成，不允许编辑')
    return
  }
  editingTag.value = tag
  formName.value = tag.name
  formGroup.value = tag.group ?? ''
  formDescription.value = tag.description ?? ''
  formError.value = ''
  showForm.value = true
}

async function handleFormSubmit() {
  const name = formName.value.trim()
  if (!name) {
    formError.value = '请输入标签名称'
    return
  }
  formError.value = ''
  try {
    if (editingTag.value) {
      await updateTag({
        path: { project_id: currentProjectId.value!, id: editingTag.value.id },
        body: { name, group: formGroup.value, description: formDescription.value.trim() },
      })
      notifySuccess('标签已更新')
    } else {
      await createTag({
        path: { project_id: currentProjectId.value! },
        body: { name, group: formGroup.value, description: formDescription.value.trim() },
      })
      notifySuccess('标签已创建')
    }
    showForm.value = false
  } catch (e) {
    formError.value = formatHttpError(e, '保存失败，请重试')
  }
}

// ─── 删除 ──────────────────────────────────────────────────
async function handleDelete(tag: TagResp) {
  if (tag.isDefault) {
    // 默认标签由系统在项目创建时写入，应用层禁止删除。
    notifyWarning('默认标签由系统生成，不允许删除')
    return
  }
  const { confirmed } = await confirmDanger(`确定要删除标签「${tag.name}」吗？`)
  if (!confirmed) return
  try {
    await deleteTag({ path: { project_id: currentProjectId.value!, id: tag.id } })
    if (selectedId.value === tag.id) selectedId.value = null
    notifySuccess('标签已删除')
  } catch (e) {
    console.error('Delete tag failed:', e)
  }
}

function groupLabel(group: string): string {
  return group === '' ? UNGROUPED_LABEL : group
}

function categoryLabel(category: ResourceCategory): string {
  return categoryConfigMap[category]?.label ?? category
}

const groupCount = (g: TagGroupResp): number => g.count
</script>

<template>
  <ErrorState
    v-if="error"
    title="加载失败"
    description="无法获取标签列表，请检查网络连接"
    @retry="refresh"
  />

  <div v-else class="space-y-4">
    <!-- 页头（设计稿 view-tags page-head：新建标签） -->
    <PageHead title="碳排放标签" subtitle="资源 / 任务 / 用量打标，用于碳排分布切片统计">
      <button class="btn btn-primary gap-1" :disabled="isLoading" @click="openCreate()">
        <span class="material-symbols-outlined icon-sm">add</span>
        新建标签
      </button>
    </PageHead>

    <!-- 分组筛选 chips（设计稿 tag-filters：全部 / 各分组 + 计数徽标） -->
    <section class="panel px-4 py-3" aria-label="标签分组筛选">
      <div class="tag-filters" role="group" aria-label="标签分组筛选">
        <span class="filter-label">分组</span>
        <button
          type="button"
          class="tag-filter"
          :class="{ active: selectedGroup === null }"
          :aria-pressed="selectedGroup === null"
          @click="selectedGroup = null"
        >
          全部
          <span class="filter-count">{{ tags.length }}</span>
        </button>
        <button
          v-for="g in groups"
          :key="g.group"
          type="button"
          class="tag-filter"
          :class="{ active: selectedGroup === g.group }"
          :aria-pressed="selectedGroup === g.group"
          @click="selectedGroup = g.group"
        >
          {{ groupLabel(g.group) }}
          <span class="filter-count">{{ groupCount(g) }}</span>
        </button>
      </div>
    </section>

    <div class="space-y-4">
      <!-- 标签列表（表格）：card-head 内放分组内新建 + 搜索框 -->
      <section class="panel p-0" aria-labelledby="tag-list-title">
        <div class="card-head">
          <h2 id="tag-list-title" class="section-title m-0">
            标签列表
            <span class="text-xs font-num text-fg-muted font-normal">{{ visibleTags.length }}</span>
          </h2>
          <div class="toolbar">
            <button
              v-if="selectedGroup !== null"
              class="btn btn-ghost btn-sm"
              @click="openCreate(selectedGroup === UNGROUPED_LABEL ? '' : selectedGroup)"
            >
              <span class="material-symbols-outlined icon-sm">add</span>
              添加到此分组
            </button>
            <label class="input input-sm flex w-52 items-center gap-2">
              <span class="material-symbols-outlined icon-sm text-fg-subtle">search</span>
              <input
                v-model="searchQuery"
                type="text"
                class="w-full bg-transparent"
                placeholder="搜索标签"
              />
            </label>
          </div>
        </div>

          <div class="overflow-x-auto">
            <table class="table">
              <thead>
                <tr>
                  <th>标签名称</th>
                  <th class="w-28">分组</th>
                  <th>描述</th>
                  <th class="w-[120px] text-center">操作</th>
                </tr>
              </thead>
              <tbody>
                <template v-if="!isLoading && pagedTags.length > 0">
                  <tr
                    v-for="tag in pagedTags"
                    :key="tag.id"
                    class="cursor-pointer"
                    :class="
                      selectedId === tag.id ? 'bg-primary/10' : 'hover:bg-base-300/30'
                    "
                    @click="selectedId = tag.id"
                  >
                    <td>
                      <span class="font-medium text-base-content">{{ tag.name }}</span>
                      <span
                        v-if="tag.isDefault"
                        class="ml-2 text-[10px] font-mono px-1.5 py-0.5 rounded-full bg-primary/12 text-primary"
                        title="项目级默认标签，由系统在项目创建时生成，不允许编辑/删除"
                      >
                        默认
                      </span>
                    </td>
                    <td class="text-fg-muted">{{ groupLabel(tag.group) }}</td>
                    <td class="text-fg-muted max-w-56 truncate">{{ tag.description || '—' }}</td>
                    <td>
                      <div class="flex items-center justify-center gap-1">
                        <button
                          type="button"
                          class="action-text"
                          title="编辑标签"
                          :disabled="tag.isDefault"
                          @click.stop="openEdit(tag)"
                        >
                          编辑
                        </button>
                        <button
                          type="button"
                          class="action-text action-delete"
                          title="删除标签"
                          :disabled="tag.isDefault"
                          @click.stop="handleDelete(tag)"
                        >
                          删除
                        </button>
                      </div>
                    </td>
                  </tr>
                </template>
                <tr v-else-if="isLoading">
                  <td colspan="4" class="text-center py-10">
                    <span class="loading loading-spinner loading-md text-primary" />
                  </td>
                </tr>
                <tr v-else>
                  <td colspan="4" class="text-center py-10">
                    <span class="material-symbols-outlined icon-2xl text-fg-subtle">label_off</span>
                    <p class="text-sm text-fg-muted mt-2">
                      {{ searchQuery ? '未找到匹配的标签' : '暂无标签' }}
                    </p>
                    <p class="text-xs text-fg-subtle mt-1">点击右上角「添加标签」创建第一个标签</p>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-if="visibleTags.length > 0" class="border-t border-base-content/5">
            <PaginationBar
              v-model:current="tagPage"
              v-model:page-size="tagPageSize"
              :total="visibleTags.length"
            />
          </div>
        </section>

        <!-- 标签详情 -->
        <section class="panel p-0" aria-labelledby="tag-detail-title">
          <div class="card-head">
            <h2 id="tag-detail-title" class="section-title m-0">标签详情</h2>
          </div>
          <div class="card-body">
            <div v-if="!selectedTag" class="py-8 text-center">
              <div
                class="w-14 h-14 rounded-full bg-base-300/60 flex items-center justify-center mx-auto mb-3"
              >
                <span class="material-symbols-outlined icon-2xl text-fg-subtle">label_off</span>
              </div>
              <p class="text-fg-muted text-sm">从上方列表选择一个标签查看详情</p>
            </div>
            <div v-else class="space-y-4">
            <div>
              <span
                class="text-[10px] font-mono px-1.5 py-0.5 rounded-full bg-base-300/60 text-fg-muted"
              >
                {{ groupLabel(selectedTag.group ?? '') }}
              </span>
              <div class="flex items-start justify-between gap-4 mt-1">
                <div>
                  <div class="flex items-center gap-2">
                    <h3 class="text-lg font-semibold text-base-content">
                      {{ selectedTag.name }}
                    </h3>
                    <span
                      v-if="selectedTag.isDefault"
                      class="text-[10px] font-mono px-1.5 py-0.5 rounded-full bg-primary/12 text-primary"
                    >
                      默认
                    </span>
                  </div>
                  <p v-if="selectedTag.description" class="text-xs text-fg-subtle mt-1">
                    {{ selectedTag.description }}
                  </p>
                  <p v-if="selectedTag.isDefault" class="text-xs text-fg-subtle mt-1">
                    该标签由系统在项目创建时生成，禁止修改或删除。
                  </p>
                </div>
                <div v-if="!selectedTag.isDefault" class="flex items-center gap-2 shrink-0">
                  <button class="btn btn-ghost" @click="openEdit(selectedTag)">
                    <span class="material-symbols-outlined icon-sm">edit</span>
                    编辑
                  </button>
                  <button
                    class="btn btn-ghost btn-sm text-error"
                    @click="handleDelete(selectedTag)"
                  >
                    <span class="material-symbols-outlined icon-sm">delete</span>
                    删除
                  </button>
                </div>
              </div>
            </div>

            <div class="grid grid-cols-2 gap-3">
              <div class="rounded-field bg-base-200/60 border border-base-content/20 px-4 py-3">
                <p class="text-[11px] text-fg-subtle">直接关联资源</p>
                <p class="font-mono text-lg font-semibold text-base-content mt-0.5">
                  {{ resLoading ? '…' : totalCount }}
                  <span class="text-xs font-normal text-fg-subtle">种</span>
                </p>
              </div>
              <div class="rounded-field bg-base-200/60 border border-base-content/20 px-4 py-3">
                <p class="text-[11px] text-fg-subtle">创建时间</p>
                <p class="font-mono text-lg font-semibold text-base-content mt-0.5">
                  {{ createdDate }}
                </p>
              </div>
            </div>

            <div>
              <div class="flex items-center gap-2 mb-2">
                <h3 class="text-sm font-medium text-base-content">关联资源</h3>
                <span
                  class="text-[10px] font-mono px-1.5 py-0.5 rounded-full bg-primary/12 text-primary"
                >
                  {{ totalCount }}
                </span>
              </div>
              <div class="panel p-0 overflow-x-auto">
                <table class="table">
                  <thead>
                    <tr>
                      <th>资源名称</th>
                      <th>类别</th>
                      <th>单位</th>
                      <th colspan="2" class="text-center">单价</th>
                      <th colspan="2" class="text-center">碳排放因子</th>
                    </tr>
                  </thead>
                  <tbody>
                    <template v-if="resources.length > 0">
                      <tr
                        v-for="resource in resources"
                        :key="resource.id"
                        class="hover:bg-base-300/30"
                      >
                        <td>
                          <div class="font-medium text-base-content">{{ resource.name }}</div>
                        </td>
                        <td class="text-fg-muted">{{ categoryLabel(resource.category) }}</td>
                        <td class="text-fg-muted">{{ resource.unit }}</td>
                        <td class="table-num w-24 pr-1">
                          <span class="font-num font-medium">{{
                            fmtNumber(resource.unitPrice, 2)
                          }}</span>
                        </td>
                        <td class="w-20 pl-0">
                          <span class="text-neutral-content text-xs">元/{{ resource.unit }}</span>
                        </td>
                        <td class="table-num w-24 pr-1">
                          <span class="font-num">{{ fmtNumber(resource.carbonFactor, 2) }}</span>
                        </td>
                        <td class="w-24 pl-0">
                          <span class="text-neutral-content text-xs text-nowrap"
                            >kg/{{ resource.unit }}</span
                          >
                        </td>
                      </tr>
                    </template>
                    <TableEmptyState
                      v-else
                      :colspan="7"
                      title="暂无直接关联资源"
                      description="在「资源管理 → 打标」中为资源挂载此标签"
                      icon="inventory_2"
                    />
                  </tbody>
                </table>
              </div>
              <PaginationBar
                v-if="totalCount > resPageSize"
                v-model:current="resPage"
                v-model:page-size="resPageSize"
                :total="totalCount"
                class="mt-2"
              />
            </div>
          </div>
          </div>
        </section>
    </div>

    <!-- 新建/编辑标签弹窗 -->
    <BaseModal
      v-model:open="showForm"
      :title="editingTag ? '编辑标签' : '新建标签'"
      class="max-w-md"
      @close="showForm = false"
    >
      <form class="space-y-4" @submit.prevent="handleFormSubmit">
        <div class="fieldset">
          <label class="fieldset-label">标签名称</label>
          <input v-model="formName" class="input" placeholder="如：商品混凝土" type="text" />
        </div>
        <div class="fieldset">
          <label class="fieldset-label">展示分组</label>
          <input
            v-model="formGroup"
            class="input"
            list="group-suggestions"
            placeholder="如：材料 / 运输（留空=未分组）"
            type="text"
          />
          <datalist id="group-suggestions">
            <option v-for="g in groupSuggestions" :key="g" :value="g" />
          </datalist>
          <span class="text-xs text-fg-subtle">分组仅用于界面归类展示，可自由填写</span>
        </div>
        <div class="fieldset">
          <label class="fieldset-label">描述</label>
          <input v-model="formDescription" class="input" placeholder="可选" type="text" />
        </div>
        <div v-if="formError" class="alert alert-error alert-sm">
          <span class="material-symbols-outlined icon-sm">error</span>
          <span class="text-sm">{{ formError }}</span>
        </div>
        <div class="modal-action">
          <button class="btn btn-ghost" type="button" @click="showForm = false">取消</button>
          <button class="btn btn-primary" type="submit" :disabled="isSubmitting">
            <span v-if="isSubmitting" class="loading loading-spinner loading-xs"></span>
            {{ editingTag ? '保存' : '创建' }}
          </button>
        </div>
      </form>
    </BaseModal>
  </div>
</template>
