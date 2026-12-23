/**
 * 决策工具看板 API 封装
 *
 * 封装后端 /projects/{project_id}/decision/* 只读聚合接口，
 * 供「碳排放 / 进度 / 成本 / 多目标优化结果」四个展示看板共用。
 */
import { computed, type Ref } from 'vue'
import { useQuery } from '@pinia/colada'
import { useProjectContext } from '@/composables/useProjectContext'
import {
  getDecisionTasksQuery,
  getDecisionCostCompositionQuery,
  getDecisionMachineryQuery,
  getDecisionIndicatorsQuery,
  getDecisionProgressCompareQuery,
  getDecisionSensitivityQuery,
  getDecisionMonthlyCompareQuery,
} from '@/client/@pinia/colada.gen'

export type DecisionScope = 'ACTUAL' | 'PLANNED' | 'ALL'

export type SensitivityKind = 'carbon_price' | 'irr' | 'management_rate'

export type ScopeSource = Ref<DecisionScope> | (() => DecisionScope)

function resolveScope(scope: ScopeSource): DecisionScope {
  return typeof scope === 'function' ? scope() : scope.value
}

export interface DecisionQueryOptions {
  /** 优化运行 ID（可选；缺省取最新成功运行的等权综合最优解） */
  runId?: () => string | null | undefined
  /** 帕累托解 ID（可选） */
  solutionId?: () => number | null | undefined
}

export function useDecisionTasks(scope: ScopeSource) {
  const { currentProjectId } = useProjectContext()
  const { state, asyncStatus, error, refresh } = useQuery(() => ({
    ...getDecisionTasksQuery({
      path: { project_id: currentProjectId.value! },
      query: { usageType: resolveScope(scope) },
    }),
    enabled: currentProjectId.value !== null,
  }))
  return {
    data: computed(() => state.value?.data),
    items: computed(() => state.value?.data?.items ?? []),
    isLoading: computed(() => asyncStatus.value === 'loading'),
    error,
    refresh,
  }
}

export function useDecisionCostComposition(scope: ScopeSource) {
  const { currentProjectId } = useProjectContext()
  const { state, asyncStatus, error, refresh } = useQuery(() => ({
    ...getDecisionCostCompositionQuery({
      path: { project_id: currentProjectId.value! },
      query: { usageType: resolveScope(scope) },
    }),
    enabled: currentProjectId.value !== null,
  }))
  return {
    data: computed(() => state.value?.data),
    isLoading: computed(() => asyncStatus.value === 'loading'),
    error,
    refresh,
  }
}

export function useDecisionMachinery(scope: ScopeSource) {
  const { currentProjectId } = useProjectContext()
  const { state, asyncStatus, error, refresh } = useQuery(() => ({
    ...getDecisionMachineryQuery({
      path: { project_id: currentProjectId.value! },
      query: { usageType: resolveScope(scope) },
    }),
    enabled: currentProjectId.value !== null,
  }))
  return {
    items: computed(() => state.value?.data?.items ?? []),
    isLoading: computed(() => asyncStatus.value === 'loading'),
    error,
    refresh,
  }
}

export function useDecisionIndicators(
  scope: ScopeSource,
  options?: DecisionQueryOptions,
) {
  const { currentProjectId } = useProjectContext()
  const { state, asyncStatus, error, refresh } = useQuery(() => ({
    ...getDecisionIndicatorsQuery({
      path: { project_id: currentProjectId.value! },
      query: {
        usageType: resolveScope(scope),
        runId: options?.runId?.() ?? undefined,
        solutionId: options?.solutionId?.() ?? undefined,
      },
    }),
    enabled: currentProjectId.value !== null,
  }))
  return {
    data: computed(() => state.value?.data),
    items: computed(() => state.value?.data?.items ?? []),
    isLoading: computed(() => asyncStatus.value === 'loading'),
    error,
    refresh,
  }
}

export function useDecisionProgressCompare(options?: DecisionQueryOptions) {
  const { currentProjectId } = useProjectContext()
  const { state, asyncStatus, error, refresh } = useQuery(() => ({
    ...getDecisionProgressCompareQuery({
      path: { project_id: currentProjectId.value! },
      query: {
        runId: options?.runId?.() ?? undefined,
        solutionId: options?.solutionId?.() ?? undefined,
      },
    }),
    enabled: currentProjectId.value !== null,
  }))
  return {
    data: computed(() => state.value?.data),
    isLoading: computed(() => asyncStatus.value === 'loading'),
    error,
    refresh,
  }
}

export function useDecisionSensitivity(
  kind: Ref<SensitivityKind> | (() => SensitivityKind),
  runId?: () => string | null | undefined,
) {
  const { currentProjectId } = useProjectContext()
  const kindGetter = typeof kind === 'function' ? kind : () => kind.value
  const { state, asyncStatus, error, refresh } = useQuery(() => ({
    ...getDecisionSensitivityQuery({
      path: { project_id: currentProjectId.value! },
      query: {
        kind: kindGetter(),
        runId: runId?.() ?? undefined,
      },
    }),
    enabled: currentProjectId.value !== null,
  }))
  return {
    data: computed(() => state.value?.data),
    points: computed(() => state.value?.data?.points ?? []),
    isLoading: computed(() => asyncStatus.value === 'loading'),
    error,
    refresh,
  }
}

export function useDecisionMonthlyCompare(options?: DecisionQueryOptions) {
  const { currentProjectId } = useProjectContext()
  const { state, asyncStatus, error, refresh } = useQuery(() => ({
    ...getDecisionMonthlyCompareQuery({
      path: { project_id: currentProjectId.value! },
      query: {
        runId: options?.runId?.() ?? undefined,
        solutionId: options?.solutionId?.() ?? undefined,
      },
    }),
    enabled: currentProjectId.value !== null,
  }))
  return {
    data: computed(() => state.value?.data),
    months: computed(() => state.value?.data?.months ?? []),
    isLoading: computed(() => asyncStatus.value === 'loading'),
    error,
    refresh,
  }
}
