import { computed } from 'vue'
import { useQuery, useMutation, useQueryCache } from '@pinia/colada'
import { useProjectContext } from '@/composables/useProjectContext'
import { FETCH_ALL_PAGE_SIZE } from '@/constants/pagination'
import {
  listBlocksQuery,
  listBlocksQueryKey,
  createBlockMutation,
  updateBlockMutation,
  deleteBlockMutation,
  listBuildingsQuery,
  listBuildingsQueryKey,
  createBuildingMutation,
  updateBuildingMutation,
  deleteBuildingMutation,
  listTasksQueryKey,
  listPlanTasksQueryKey,
} from '@/client/@pinia/colada.gen'

/**
 * 项目空间结构（区块 / 楼栋）API 封装。
 *
 * 工序可关联区块或楼栋，因此区块/楼栋变更（改名、删除）需要同时
 * 失效任务列表缓存，保证工序表中的关联名称即时刷新。
 */
export function useStructureApi() {
  const queryCache = useQueryCache()
  const { currentProjectId } = useProjectContext()

  const invalidateBlocksCache = () =>
    queryCache.invalidateQueries({
      key: listBlocksQueryKey({ path: { project_id: currentProjectId.value! } }),
    })
  const invalidateBuildingsCache = () =>
    queryCache.invalidateQueries({
      key: listBuildingsQueryKey({ path: { project_id: currentProjectId.value! } }),
    })
  const invalidateTasksCache = () => {
    const path = { path: { project_id: currentProjectId.value! } }
    return Promise.all([
      queryCache.invalidateQueries({ key: listTasksQueryKey(path) }),
      queryCache.invalidateQueries({ key: listPlanTasksQueryKey(path) }),
    ])
  }

  // ──── 区块 ────────────────────────────────────────────────

  const {
    state: blocksState,
    asyncStatus: blocksAsyncStatus,
    error: blocksError,
    refresh: refreshBlocks,
  } = useQuery(() =>
    listBlocksQuery({
      path: { project_id: currentProjectId.value! },
      query: { per_page: FETCH_ALL_PAGE_SIZE },
    }),
  )

  const blocks = computed(() => blocksState.value?.data?.items ?? [])
  const isLoadingBlocks = computed(() => blocksAsyncStatus.value === 'loading')

  const { mutateAsync: createBlock, asyncStatus: createBlockStatus } = useMutation({
    ...createBlockMutation(),
    onSuccess: () => invalidateBlocksCache(),
  })
  const { mutateAsync: updateBlock, asyncStatus: updateBlockStatus } = useMutation({
    ...updateBlockMutation(),
    onSuccess: async () => {
      await invalidateBlocksCache()
      await invalidateTasksCache()
    },
  })
  const { mutateAsync: deleteBlock, asyncStatus: deleteBlockStatus } = useMutation({
    ...deleteBlockMutation(),
    onSuccess: async () => {
      // 删除区块会 SET NULL 解除楼栋/工序关联，三份缓存都要失效
      await invalidateBlocksCache()
      await invalidateBuildingsCache()
      await invalidateTasksCache()
    },
  })

  // ──── 楼栋 ────────────────────────────────────────────────

  const {
    state: buildingsState,
    asyncStatus: buildingsAsyncStatus,
    error: buildingsError,
    refresh: refreshBuildings,
  } = useQuery(() =>
    listBuildingsQuery({
      path: { project_id: currentProjectId.value! },
      query: { per_page: FETCH_ALL_PAGE_SIZE },
    }),
  )

  const buildings = computed(() => buildingsState.value?.data?.items ?? [])
  const isLoadingBuildings = computed(() => buildingsAsyncStatus.value === 'loading')

  const { mutateAsync: createBuilding, asyncStatus: createBuildingStatus } = useMutation({
    ...createBuildingMutation(),
    onSuccess: () => invalidateBuildingsCache(),
  })
  const { mutateAsync: updateBuilding, asyncStatus: updateBuildingStatus } = useMutation({
    ...updateBuildingMutation(),
    onSuccess: async () => {
      await invalidateBuildingsCache()
      await invalidateTasksCache()
    },
  })
  const { mutateAsync: deleteBuilding, asyncStatus: deleteBuildingStatus } = useMutation({
    ...deleteBuildingMutation(),
    onSuccess: async () => {
      // 删除楼栋会 SET NULL 解除工序关联
      await invalidateBuildingsCache()
      await invalidateTasksCache()
    },
  })

  const isSubmitting = computed(
    () =>
      createBlockStatus.value === 'loading' ||
      updateBlockStatus.value === 'loading' ||
      createBuildingStatus.value === 'loading' ||
      updateBuildingStatus.value === 'loading',
  )

  return {
    // 区块
    blocks,
    isLoadingBlocks,
    blocksError,
    refreshBlocks,
    createBlock,
    updateBlock,
    deleteBlock,
    deleteBlockStatus,

    // 楼栋
    buildings,
    isLoadingBuildings,
    buildingsError,
    refreshBuildings,
    createBuilding,
    updateBuilding,
    deleteBuilding,
    deleteBuildingStatus,

    isSubmitting,
  }
}
