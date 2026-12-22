<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import AllocateTable from '@/components/daily-report/AllocateTable.vue'
import ReportSteps from '@/components/daily-report/ReportSteps.vue'
import { useDailyReportStoreV2 } from '@/stores/report'
import AllocationByTask from '@/components/daily-report/AllocationByTask.vue'
import { useProjectContext } from '@/composables/useProjectContext'
import { rebuildAllocationProfileMutation } from '@/client/@pinia/colada.gen'
import { useMutation } from '@pinia/colada'
import { useToast } from '@/composables/useToast'
import { formatHttpError } from '@/utils/error'

definePage({
  meta: {
    title: '分配工序',
    icon: 'assignment',
    // 从侧边栏隐藏：日报向导仅从「资源使用量」页进入
    showInNav: false,
    parentName: '/project/[projectId]/daily-report',
    navOrder: 3,
  },
})

const router = useRouter()
const storeV2 = useDailyReportStoreV2()
const { currentProjectId } = useProjectContext()
const { notifySuccess, notifyError, notifyWarning } = useToast()

const selectedTaskId = ref<number | null>(null)
const isAllocationValid = ref(true)
const isGuessing = ref(false)
const isRebuilding = ref(false)

const rebuildProfileMute = useMutation(rebuildAllocationProfileMutation())

const strategyLabel = computed(() => {
  switch (storeV2.guessInfo?.strategy) {
    case 'UNIFORM':
      return '均匀参考值'
    case 'REGRESSION':
      return '区间回归'
    default:
      return ''
  }
})

const signalUnitLabel = computed(() => {
  switch (storeV2.guessInfo?.signalUnit) {
    case 'QUANTITY':
      return '工程量'
    case 'PERCENT':
      return '百分点'
    case 'MIXED':
      return '混合单位'
    default:
      return ''
  }
})

function signalUnitText(unit?: string) {
  switch (unit) {
    case 'QUANTITY':
      return '工程量'
    case 'PERCENT':
      return '百分点'
    case 'MIXED':
      return '混合单位'
    default:
      return '百分点'
  }
}

// 自动猜测：模型按强度档案分摊，人工可继续修改
async function handleGuess() {
  if (isGuessing.value) return
  isGuessing.value = true
  try {
    await storeV2.guessAllocation()
    const warnings = storeV2.guessInfo?.warnings ?? []
    if (warnings.length > 0) {
      for (const w of warnings) notifyWarning({ title: '猜测提示', description: w })
    } else {
      const unitPart = signalUnitLabel.value ? `（${signalUnitLabel.value}信号）` : ''
      notifySuccess({
        title: '已生成猜测分配',
        description: `使用${strategyLabel.value ?? '均匀参考值'}${unitPart}完成分摊，可人工调整`,
      })
    }
  } catch (e) {
    notifyError({ title: '猜测失败', description: formatHttpError(e, '请稍后重试') })
    console.error('Guess allocation failed:', e)
  } finally {
    isGuessing.value = false
  }
}

// 更新历史参考值：用全部进度与用量历史重新估计强度
async function handleRebuild() {
  if (isRebuilding.value) return
  isRebuilding.value = true
  try {
    const resp = await rebuildProfileMute.mutateAsync({
      path: { project_id: currentProjectId.value! },
    })
    const diag = resp.profile.diagnostics
    notifySuccess({
      title: '历史参考值已更新',
      description: `估计方式：${
        resp.profile.strategy === 'REGRESSION' ? '区间回归' : '均匀参考值'
      }（${signalUnitText(diag.signalUnit)}信号）；区间长度 ${resp.profile.intervalDays} 天；方程数 ${diag.intervalCount}`,
    })
  } catch (e) {
    notifyError({
      title: '重建历史参考值失败',
      description: formatHttpError(e, '请稍后重试'),
    })
    console.error('Rebuild profile failed:', e)
  } finally {
    isRebuilding.value = false
  }
}

// 数据未就绪引导:仅用于主体显示说明,不进行自动跳转
type BlockInfo = { title: string; description: string; target: string; label: string } | null
const blockInfo = computed<BlockInfo>(() => {
  if (!storeV2.batchId || storeV2.parsedResourceItems.length === 0) {
    return {
      title: '尚未导入日报',
      description: '分配前需要先在导入日报页面上传文件并解析。',
      target: './import',
      label: '导入日报',
    }
  }
  if (storeV2.currentPhase === 'PENDING') {
    return {
      title: '请先完成资源核对',
      description: '分配前需要先在资源核对页面确认资源映射关系。',
      target: './review',
      label: '资源核对',
    }
  }
  return null
})

const isReadyToAllocate = computed(() => blockInfo.value === null)
const blockTitle = computed(() => blockInfo.value?.title ?? '')
const blockDescription = computed(() => blockInfo.value?.description ?? '')
const guideTarget = computed(() => blockInfo.value?.target ?? '')
const guideLabel = computed(() => blockInfo.value?.label ?? '')

// 待分配条数：已提交核对且未跳过的资源中，分配总量仍小于用量的条数
const pendingCount = computed(() => {
  let count = 0
  for (const item of storeV2.mappingDecision) {
    if (item.action == 'SKIP') continue
    let allocated = 0
    for (const quantities of storeV2.allocatedResourceQuantities.values()) {
      allocated += quantities[item.resourceName] ?? 0
    }
    if (allocated < item.quantity) count++
  }
  return count
})

function goToGuide() {
  if (guideTarget.value) router.push(guideTarget.value)
}

async function goToConfirm() {
  await storeV2.allocateResources()
  // 确认/提交职责已上移到「资源使用量」页的录入子页（含进度与一键提交）
  await router.push(`/project/${currentProjectId.value}/resource-usage/entry`)
}
</script>

<template>
  <div class="p-6 pb-24">
    <!-- 数据未就绪:大空白态 -->
    <div v-if="!isReadyToAllocate" class="text-center py-8">
      <div
        class="w-20 h-20 rounded-full bg-base-200 flex items-center justify-center mx-auto mb-4 border border-base-300"
      >
        <span class="material-symbols-outlined icon-2xl text-base-content/30">pending_actions</span>
      </div>
      <h3 class="text-lg font-semibold text-base-content/70 mb-2">{{ blockTitle }}</h3>
      <p class="text-fg-subtle mb-4">{{ blockDescription }}</p>
      <button class="btn btn-primary" @click="goToGuide">
        <span class="material-symbols-outlined">arrow_forward</span>
        <span>前往 {{ guideLabel }}</span>
      </button>
    </div>

    <!-- 数据已就绪:正常内容 -->
    <div v-else class="space-y-4">
      <ReportSteps :current="3" />
      <div class="card">
        <div class="card-head">
          <div class="card-title">工序资源分配</div>
          <div class="flex items-center gap-2">
            <button class="btn btn-sm" :disabled="isRebuilding" @click="handleRebuild">
              <span v-if="isRebuilding" class="loading loading-spinner loading-xs"></span>
              <span v-else class="material-symbols-outlined icon-sm">refresh</span>
              <span>{{ isRebuilding ? '更新中...' : '更新历史参考值' }}</span>
            </button>
            <button class="btn btn-sm btn-info" :disabled="isGuessing" @click="handleGuess">
              <span v-if="isGuessing" class="loading loading-spinner loading-xs"></span>
              <span v-else class="material-symbols-outlined icon-sm">auto_awesome</span>
              <span>{{ isGuessing ? '猜测中...' : '自动猜测分配' }}</span>
            </button>
          </div>
        </div>
        <div class="card-body space-y-4">
          <!-- 猜测结果说明 -->
          <div
            v-if="storeV2.guessInfo"
            class="alert alert-sm"
            :class="storeV2.guessInfo.warnings.length > 0 ? 'alert-warning' : 'alert-info'"
            role="status"
          >
            <span class="material-symbols-outlined icon-sm">insights</span>
            <span>
              本批使用{{ strategyLabel
              }}<template v-if="signalUnitLabel">（{{ signalUnitLabel }}信号）</template>完成分摊
              <template v-if="storeV2.guessInfo.profileId != null">
                （历史参考值档案 #{{ storeV2.guessInfo.profileId }}）
              </template>
              ，未改动的行将标记为「模型」，人工修改过的行标记为「人工」。
            </span>
          </div>

          <AllocationByTask v-model:selected-task-id="selectedTaskId" :disable-action="false" />

          <AllocateTable
            v-model:task-id="selectedTaskId"
            v-model:is-allocation-valid="isAllocationValid"
          />

          <!-- 未选择工序提示 -->
          <div v-if="!selectedTaskId" class="p-6 text-center">
            <div
              class="w-16 h-16 rounded-full bg-base-300 flex items-center justify-center mx-auto mb-3"
            >
              <span class="material-symbols-outlined icon-xl text-fg-subtle">touch_app</span>
            </div>
            <p class="text-fg-subtle">请从上方选择一个工序开始分配资源</p>
          </div>

          <div v-if="storeV2.error" class="alert alert-error alert-sm" role="alert">
            <span class="material-symbols-outlined icon-sm">error</span>
            <span>{{ storeV2.error }}</span>
          </div>
        </div>

        <!-- 底部操作条：左侧待分配提示 + 右侧确认提交 -->
        <div class="card-body border-t border-base-300 flex items-center justify-between gap-3">
          <span class="text-sm text-fg-muted">{{ pendingCount }} 条待分配</span>
          <button
            class="btn btn-primary"
            :disabled="storeV2.isLoading || !isAllocationValid"
            @click="goToConfirm"
          >
            <span v-if="storeV2.isLoading" class="loading loading-spinner loading-xs"></span>
            <span v-else class="material-symbols-outlined">arrow_forward</span>
            <span>{{ storeV2.isLoading ? '处理中...' : '确认提交' }}</span>
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
