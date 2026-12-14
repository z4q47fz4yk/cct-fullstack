<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import BasicLayout from '@/components/layout/BasicLayout.vue'
import BaseModal from '@/components/ui/BaseModal.vue'
import SegmentControl from '@/components/common/SegmentControl.vue'
import PaginationBar from '@/components/common/PaginationBar.vue'
import { useProjectApi } from '@/composables/useProjectApi'
import { useConfirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'
import { formatHttpError } from '@/utils/error'
import type { ProjectResp } from '@/client/types.gen'

definePage({
  meta: {
    title: '项目列表',
    description: '选择或创建一个施工项目开始优化',
    icon: 'home',
    showInNav: true,
    navOrder: 0,
  },
})

const router = useRouter()
const api = useProjectApi()
const { projects, isLoading, error, createProject, isCreating } = api
const { notifyError, notifySuccess } = useToast()
const { confirmDanger } = useConfirm()

// 创建项目对话框
const showCreateDialog = ref(false)
const newProjectName = ref('')
const newProjectDescription = ref('')

// 视图切换：卡片 / 列表（设计稿 tabbar）
const viewMode = ref<'card' | 'list'>('card')

// 项目列表分页（客户端）
const currentPage = ref(1)
const pageSize = ref(10)
const pagedProjects = computed(() => {
  const start = (currentPage.value - 1) * pageSize.value
  return projects.value.slice(start, start + pageSize.value)
})
watch([() => projects.value.length, pageSize], () => {
  const pages = Math.max(1, Math.ceil(projects.value.length / pageSize.value))
  if (currentPage.value > pages) currentPage.value = pages
})

// 设计稿交互：点击项目卡片 / 进入按钮 → 项目信息页
function enterProject(project: ProjectResp) {
  router.push(`/project/${project.id}/settings/info`)
}

function openCreateDialog() {
  showCreateDialog.value = true
  newProjectName.value = ''
  newProjectDescription.value = ''
}

async function handleCreate() {
  const name = newProjectName.value.trim()
  if (!name || isCreating.value) return
  try {
    const result = await createProject({
      name,
      description: newProjectDescription.value.trim() || null,
    })
    showCreateDialog.value = false
    // 创建后直接进入新项目
    if (result?.id) {
      router.push(`/project/${result.id}/schedule`)
    }
  } catch (e) {
    notifyError({
      title: '创建项目失败',
      description: formatHttpError(e, '请稍后重试'),
    })
  }
}

const deletingId = ref<number | null>(null)
async function handleDelete(project: ProjectResp) {
  const { confirmed } = await confirmDanger(
    `确定要删除项目「${project.name}」吗？项目下的工序、资源与用量数据将一并删除，且不可恢复。`,
  )
  if (!confirmed) return
  deletingId.value = project.id
  try {
    await api.deleteProject(project.id)
    notifySuccess({ title: '项目已删除' })
  } catch (e) {
    notifyError({ title: '删除项目失败', description: formatHttpError(e, '请稍后重试') })
  } finally {
    deletingId.value = null
  }
}

function fmtArea(v?: number | null) {
  return v != null ? v.toLocaleString('zh-CN') : '—'
}

function fmtDate(s: string) {
  return s.slice(0, 10)
}

/** 项目状态 → 标签（设计稿 tag：计划中/施工中/已完成） */
const STATUS_BADGE: Record<string, { label: string; cls: string }> = {
  PLANNING: { label: '计划中', cls: 'badge-info' },
  CONSTRUCTION: { label: '施工中', cls: 'badge-success' },
  COMPLETED: { label: '已完成', cls: 'badge-neutral' },
}
function statusBadge(status?: string) {
  return STATUS_BADGE[status ?? ''] ?? { label: '计划中', cls: 'badge-info' }
}
</script>

<template>
  <BasicLayout>
    <div class="w-full py-2">
      <!-- 加载状态 -->
      <div v-if="isLoading" class="flex justify-center py-8">
        <span class="loading loading-spinner loading-lg text-primary"></span>
      </div>

      <!-- 错误状态 -->
      <div v-else-if="error" class="alert alert-error">
        <span class="material-symbols-outlined">error</span>
        <span>加载项目列表失败</span>
        <button class="btn btn-sm" @click="api.refresh()">重试</button>
      </div>

      <!-- 项目列表为空 -->
      <div v-else-if="projects.length === 0" class="text-center py-8">
        <div
          class="w-20 h-20 rounded-full bg-base-200 flex items-center justify-center mx-auto mb-4"
        >
          <span class="material-symbols-outlined icon-2xl text-base-content/30">folder</span>
        </div>
        <h3 class="text-lg font-semibold text-base-content/70">暂无项目</h3>
        <p class="text-sm text-fg-subtle mt-1 mb-4">创建你的第一个项目开始使用</p>
        <button class="btn btn-primary gap-2" @click="openCreateDialog">
          <span class="material-symbols-outlined icon-sm">add</span>
          创建项目
        </button>
      </div>

      <template v-else>
        <!-- 页头：项目列表标题 + 视图切换 + 创建 -->
        <div class="flex items-center justify-between gap-3 mb-4 flex-wrap">
          <h1 class="page-title m-0">项目列表</h1>
          <div class="toolbar">
            <SegmentControl
              v-model="viewMode"
              :options="[
                { value: 'card', label: '卡片', icon: 'grid_view' },
                { value: 'list', label: '列表', icon: 'view_list' },
              ]"
              aria-label="项目视图"
            />
            <button class="btn btn-primary gap-1.5" @click="openCreateDialog">
              <span class="material-symbols-outlined icon-sm">add</span>
              创建项目
            </button>
          </div>
        </div>

        <!-- 卡片视图：每行 3 个、不分页，展示图片/地点/面积/更新日期 -->
        <div
          v-if="viewMode === 'card'"
          class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4"
        >
          <div
            v-for="project in projects"
            :key="project.id"
            class="panel panel-hover overflow-hidden cursor-pointer flex flex-col"
            @click="enterProject(project)"
          >
            <!-- 项目图片封面 -->
            <div class="h-36 w-full bg-base-200 flex items-center justify-center overflow-hidden">
              <img
                v-if="project.image_data"
                :src="project.image_data"
                :alt="project.name"
                class="h-full w-full object-cover"
              />
              <span v-else class="material-symbols-outlined icon-2xl text-fg-subtle">image</span>
            </div>
            <div class="p-4 flex flex-col flex-1 gap-2.5">
              <div class="flex items-start justify-between gap-2">
                <h3 class="font-semibold text-base-content truncate" :title="project.name">
                  {{ project.name }}
                </h3>
                <span class="badge shrink-0" :class="statusBadge(project.status).cls">
                  <span class="w-1.5 h-1.5 rounded-full bg-current" />{{
                    statusBadge(project.status).label
                  }}
                </span>
              </div>
              <div class="text-xs text-fg-muted truncate flex items-center gap-1">
                <span class="material-symbols-outlined icon-xs shrink-0">location_on</span>
                {{
                  [project.province, project.city].filter(Boolean).join(' · ') || '未设置建设地点'
                }}
              </div>
              <!-- 占地面积 / 总建筑面积 / 更新日期：一行三列 -->
              <dl class="grid grid-cols-3 gap-2 text-xs">
                <div class="min-w-0">
                  <dt class="text-fg-subtle whitespace-nowrap">占地面积(m²)</dt>
                  <dd class="font-num font-medium text-base-content mt-0.5 truncate">
                    {{ fmtArea(project.land_area) }}
                  </dd>
                </div>
                <div class="min-w-0">
                  <dt class="text-fg-subtle whitespace-nowrap">总建面(m²)</dt>
                  <dd class="font-num font-medium text-base-content mt-0.5 truncate">
                    {{ fmtArea(project.building_area) }}
                  </dd>
                </div>
                <div class="min-w-0">
                  <dt class="text-fg-subtle whitespace-nowrap">更新日期</dt>
                  <dd class="text-fg-muted mt-0.5 whitespace-nowrap">
                    {{ fmtDate(project.updated_at) }}
                  </dd>
                </div>
              </dl>
              <div class="mt-auto pt-1 flex items-center justify-end gap-2">
                <button
                  type="button"
                  class="btn btn-sm btn-ghost gap-1"
                  @click.stop="enterProject(project)"
                >
                  <span class="material-symbols-outlined icon-xs">login</span>
                  进入
                </button>
                <button
                  type="button"
                  class="btn btn-sm btn-ghost gap-1 text-error hover:bg-error/10"
                  :disabled="deletingId === project.id"
                  @click.stop="handleDelete(project)"
                >
                  <span
                    class="material-symbols-outlined icon-xs"
                    :class="{ 'loading loading-spinner': deletingId === project.id }"
                  >
                    {{ deletingId === project.id ? '' : 'delete' }}
                  </span>
                  删除
                </button>
              </div>
            </div>
          </div>

          <!-- 虚线创建卡 -->
          <div
            class="panel border-dashed flex flex-col items-center justify-center gap-2 text-fg-muted min-h-[210px] cursor-pointer hover:text-primary hover:border-primary/50 transition-colors"
            @click="openCreateDialog"
          >
            <span class="material-symbols-outlined icon-xl text-fg-subtle">add</span>
            <span class="text-sm">创建新项目</span>
          </div>
        </div>

        <!-- 列表视图：清单与分页同一张卡片（项目名称左对齐，其余居中） -->
        <div v-else class="panel overflow-hidden">
          <div class="overflow-x-auto px-4">
            <table class="table">
              <thead>
                <tr>
                  <th class="text-left">项目名称</th>
                  <th class="text-center">施工状态</th>
                  <th class="text-center">建设地点</th>
                  <th class="text-center">占地面积（m²）</th>
                  <th class="text-center">总建筑面积（m²）</th>
                  <th class="text-center">更新日期</th>
                  <th class="w-[140px] text-center">操作</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="project in pagedProjects"
                  :key="project.id"
                  class="cursor-pointer"
                  @click="enterProject(project)"
                >
                  <td class="text-left font-medium text-primary">{{ project.name }}</td>
                  <td class="text-center">
                    <span class="badge" :class="statusBadge(project.status).cls">
                      <span class="w-1.5 h-1.5 rounded-full bg-current" />{{
                        statusBadge(project.status).label
                      }}
                    </span>
                  </td>
                  <td class="text-center text-fg-muted whitespace-nowrap">
                    {{ [project.province, project.city].filter(Boolean).join(' · ') || '—' }}
                  </td>
                  <td class="text-center font-num">{{ fmtArea(project.land_area) }}</td>
                  <td class="text-center font-num">{{ fmtArea(project.building_area) }}</td>
                  <td class="text-center text-fg-muted whitespace-nowrap">
                    {{ fmtDate(project.updated_at) }}
                  </td>
                  <td class="text-center whitespace-nowrap">
                    <button
                      type="button"
                      class="btn btn-sm btn-ghost gap-1"
                      @click.stop="enterProject(project)"
                    >
                      <span class="material-symbols-outlined icon-xs">login</span>
                      进入
                    </button>
                    <button
                      type="button"
                      class="btn btn-sm btn-ghost gap-1 text-error hover:bg-error/10"
                      :disabled="deletingId === project.id"
                      @click.stop="handleDelete(project)"
                    >
                      <span
                        class="material-symbols-outlined icon-xs"
                        :class="{ 'loading loading-spinner': deletingId === project.id }"
                      >
                        {{ deletingId === project.id ? '' : 'delete' }}
                      </span>
                      删除
                    </button>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <div class="border-t border-base-content/10">
            <PaginationBar
              v-model:current="currentPage"
              v-model:page-size="pageSize"
              :total="projects.length"
            />
          </div>
        </div>
      </template>
    </div>

    <!-- 创建项目对话框 -->
    <BaseModal
      v-model:open="showCreateDialog"
      title="创建新项目"
      class="max-w-md"
      @close="showCreateDialog = false"
    >
      <div class="space-y-4">
        <fieldset class="fieldset">
          <legend class="fieldset-legend">项目名称 <span class="text-error">*</span></legend>
          <input
            v-model="newProjectName"
            type="text"
            class="input w-full"
            placeholder="例如：某某高速公路项目"
            :disabled="isCreating"
          />
        </fieldset>
        <fieldset class="fieldset">
          <legend class="fieldset-legend">项目描述</legend>
          <textarea
            v-model="newProjectDescription"
            class="textarea w-full"
            placeholder="可选，简要描述项目内容"
            :disabled="isCreating"
            rows="3"
          />
        </fieldset>
      </div>
      <template #actions>
        <button class="btn btn-outline" :disabled="isCreating" @click="showCreateDialog = false">
          取消
        </button>
        <button
          class="btn btn-primary"
          :disabled="!newProjectName.trim() || isCreating"
          @click="handleCreate"
        >
          <span v-if="isCreating" class="loading loading-spinner loading-xs"></span>
          {{ isCreating ? '创建中...' : '创建' }}
        </button>
      </template>
    </BaseModal>
  </BasicLayout>
</template>
