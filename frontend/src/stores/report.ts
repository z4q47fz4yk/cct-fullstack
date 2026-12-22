import type { AllocationCreateItem, ParsedResourceItem, ResourceMappingCreateItem } from '@/client'
import { useMutation } from '@pinia/colada'
import {
  confirmMappingMutation,
  allocateResourcesMutation,
  guessBatchAllocationMutation,
  submitImportMutation,
} from '@/client/@pinia/colada.gen'
import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { useProjectStorage } from '@/composables/useProjectStorage'
import { useProjectContext } from '@/composables/useProjectContext'

type Phase = 'PENDING' | 'MAPPING' | 'ALLOCATING' | 'COMPLETED'
/** 分配值来源：模型猜测回填后未改动 → MODEL；人工改动过 → MANUAL */
type AllocationSource = 'MANUAL' | 'MODEL'

/** 一次猜测使用的估计方式与诊断信息（持久化，刷新后可恢复展示） */
export interface GuessInfo {
  strategy: string
  signalUnit?: string
  warnings: string[]
  profileId: number | null
}

function emptyGuessInfo(): GuessInfo {
  return { strategy: '', signalUnit: '', warnings: [], profileId: null }
}

export const useDailyReportStoreV2 = defineStore('report', () => {
  const { currentProjectId } = useProjectContext()

  // 当前处理阶段
  const currentPhase = useProjectStorage<Phase>('report:current-phase', 'PENDING')

  // 当前步骤索引 (0: import, 1: review, 2: allocate, 3: confirm)
  const currentStepIndex = computed(() => {
    switch (currentPhase.value) {
      case 'PENDING':
        return 0
      case 'MAPPING':
        return 1
      case 'ALLOCATING':
        return 2
      case 'COMPLETED':
        return 3
      default:
        return 0
    }
  })

  // 检查是否可以导航到指定步骤
  const canNavigateToStep = (stepIndex: number): boolean => {
    if (stepIndex <= currentStepIndex.value) return true

    // 检查是否有数据支持导航到后续步骤
    if (stepIndex === 1 && parsedResourceItems.value.length > 0) return true
    if (stepIndex === 2 && currentStepIndex.value == 2) return true
    if (stepIndex === 3 && resourceUsages.value.length > 0) return true

    return false
  }

  // 1. 上传文件进行解析
  const parsedResourceItems = useProjectStorage<ParsedResourceItem[]>(
    'report:parsed-resource-items',
    [],
  )
  const batchId = useProjectStorage('report:batch-id', '')
  // 2. 用户调整解析结果
  // 2.1 默认值
  const defaultMapping = computed<ResourceMappingCreateItem[]>(() => {
    return parsedResourceItems.value.map((item) => ({
      ...item,
      action: item.mappingStatus == 'EXACT_MATCH' ? 'USE_EXISTING' : 'SKIP',
      newResource: null,
    }))
  })
  // 2.2 用户调整的部分
  const mappingChanges = useProjectStorage<ResourceMappingCreateItem[]>(
    'report:mapping-changes',
    [],
  )
  // 2.3 最终发送的值（）
  const mappingDecision = computed<ResourceMappingCreateItem[]>(() => {
    const names = mappingChanges.value.map((item) => item.resourceName)
    return defaultMapping.value.map((item) =>
      names.includes(item.resourceName)
        ? mappingChanges.value.find((i) => i.resourceName == item.resourceName)!
        : item,
    )
  })
  const confirmMappingMute = useMutation(confirmMappingMutation())
  async function confirmMapping() {
    await confirmMappingMute.mutateAsync({
      path: { project_id: currentProjectId.value!, batch_id: batchId.value },
      body: mappingDecision.value,
    })
    currentPhase.value = 'MAPPING'
  }
  // 3. 分配
  // 3.1 已分配的资源 Map<task_id, Map<resource_name, quantity>>
  const allocatedResourceQuantities = useProjectStorage(
    'report:allocated-resource-items',
    new Map() as Map<number, Record<string, number>>,
  )
  // 3.1.1 模型猜测回填的初始值 Map<task_id, resource_name, quantity>
  // 数值与猜测值一致的行 source=MODEL；人工改动过（数值不同）的行 source=MANUAL
  const guessedQuantities = useProjectStorage(
    'report:guessed-quantities',
    new Map() as Map<number, Record<string, number>>,
  )
  // 3.1.2 模型猜测的归属比例 Map<task_id, resource_name, weight>，用于展示可信程度
  const guessedWeights = useProjectStorage(
    'report:guessed-weights',
    new Map() as Map<number, Record<string, number>>,
  )
  // 3.2 展平的资源使用（运输类条目透传 cargo，须与确认映射一致）
  const resourceUsages = computed<AllocationCreateItem[]>(() => {
    const cargoByName = new Map<string, string | null>()
    for (const item of parsedResourceItems.value) {
      cargoByName.set(item.resourceName, item.cargo ?? null)
    }
    const res = []
    for (const [taskId, resourceQuantities] of allocatedResourceQuantities.value.entries()) {
      const guessedOfTask = guessedQuantities.value.get(taskId)
      for (const [resourceName, quantity] of Object.entries(resourceQuantities)) {
        // 后端不接受 quantity 为 0 的资源
        if (quantity != 0) {
          const source: AllocationSource =
            guessedOfTask != null && guessedOfTask[resourceName] === quantity ? 'MODEL' : 'MANUAL'
          res.push({
            taskId,
            resourceName,
            quantity,
            cargo: cargoByName.get(resourceName) ?? null,
            source,
          })
        }
      }
    }
    return res
  })
  // 3.2.1 自动猜测：按强度档案把每条确认总量分摊到工序
  const guessAllocationMute = useMutation(guessBatchAllocationMutation())
  const guessInfo = useProjectStorage<GuessInfo>('report:guess-info', emptyGuessInfo())
  async function guessAllocation() {
    const resp = await guessAllocationMute.mutateAsync({
      path: { project_id: currentProjectId.value!, batch_id: batchId.value },
    })
    // 回填分配表：覆盖既有分配（模型结果可整批重算，人工行会被旧值对比覆盖）
    allocatedResourceQuantities.value.clear()
    guessedQuantities.value.clear()
    guessedWeights.value.clear()
    for (const item of resp.items) {
      if (!allocatedResourceQuantities.value.has(item.taskId)) {
        allocatedResourceQuantities.value.set(item.taskId, {})
      }
      if (!guessedQuantities.value.has(item.taskId)) {
        guessedQuantities.value.set(item.taskId, {})
      }
      if (!guessedWeights.value.has(item.taskId)) {
        guessedWeights.value.set(item.taskId, {})
      }
      allocatedResourceQuantities.value.get(item.taskId)![item.resourceName] = item.quantity
      guessedQuantities.value.get(item.taskId)![item.resourceName] = item.quantity
      guessedWeights.value.get(item.taskId)![item.resourceName] = item.weight
    }
    guessInfo.value = {
      strategy: resp.strategy,
      signalUnit: resp.signalUnit ?? '',
      warnings: resp.warnings ?? [],
      profileId: resp.profileId ?? null,
    }
  }
  // 3.3 提交
  const allocateResourcesMute = useMutation(allocateResourcesMutation())
  async function allocateResources() {
    await allocateResourcesMute.mutateAsync({
      path: { project_id: currentProjectId.value!, batch_id: batchId.value },
      body: resourceUsages.value,
    })
    currentPhase.value = 'ALLOCATING'
  }

  // 4. submit
  const submitImportMute = useMutation(submitImportMutation())
  const submitReport = async () => {
    await submitImportMute.mutateAsync({
      path: { project_id: currentProjectId.value!, batch_id: batchId.value },
    })
    currentPhase.value = 'COMPLETED'
  }

  // 5. summary stats
  const summaryStats = computed(() => {
    const totalResources = mappingDecision.value.filter((m) => m.action != 'SKIP').length
    const allocatedTasks = new Set(resourceUsages.value.map((u) => u.taskId)).size
    const totalAllocations = resourceUsages.value.length
    return { totalResources, allocatedTasks, totalAllocations }
  })

  // 6. reset
  const error = ref('')
  function reset() {
    parsedResourceItems.value = []
    batchId.value = ''
    mappingChanges.value = []
    allocatedResourceQuantities.value.clear()
    guessedQuantities.value.clear()
    guessedWeights.value.clear()
    guessInfo.value = emptyGuessInfo()
    error.value = ''
    currentPhase.value = 'PENDING'
  }

  return {
    isLoading: computed(
      () =>
        confirmMappingMute.isLoading.value ||
        allocateResourcesMute.isLoading.value ||
        guessAllocationMute.isLoading.value ||
        submitImportMute.isLoading.value,
    ),
    currentPhase,
    currentStepIndex,
    canNavigateToStep,
    parsedResourceItems,
    batchId,
    mappingDecision,
    mappingChanges,
    confirmMapping,
    allocatedResourceQuantities,
    guessedQuantities,
    guessedWeights,
    guessInfo,
    guessAllocation,
    resourceUsages,
    allocateResources,
    submitReport,
    summaryStats,
    reset,
    error,
  }
})
