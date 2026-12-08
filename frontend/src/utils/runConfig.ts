/**
 * 优化参数（RunConfig）前端字段级校验规则
 *
 * 与后端 schema 约束对齐（openapi.json /components/schemas/RunConfig）：
 * - popSize / maxGen：正整数（NSGA-II 种群至少 4 个个体）
 * - irr：0 ~ 10；acceleratedRatio：0.1 ~ 1；maxOffset：非负整数
 * - accelEmissionFactor：1 ~ 2；lowCarbonCostRate：0 ~ 0.4
 * - calibrationDurationDrop：0.01 ~ 0.99；calibrationCostRise：0.01 ~ 1
 *
 * 标定参数还要求直接成本增加比例小于 r/(1-r)，保证加速成本曲线截距为正。
 * 在「开始优化」提交前做字段级校验，避免非法参数直发后端、
 * 仅弹「启动优化失败」而无字段级提示。
 */
import type { RunConfig } from '@/client/types.gen'

export type RunConfigKey =
  | 'popSize'
  | 'maxGen'
  | 'irr'
  | 'acceleratedRatio'
  | 'maxOffset'
  | 'accelEmissionFactor'
  | 'lowCarbonCostRate'
  | 'calibrationDurationDrop'
  | 'calibrationCostRise'

export interface RunConfigRule {
  /** 允许最小值（含） */
  min: number
  /** 允许最大值（含） */
  max: number
  /** 输入步进 */
  step: number
  /** 是否必须为整数 */
  integer?: boolean
  /** 校验失败（含未填写）提示文案 */
  message: string
}

export const RUN_CONFIG_RULES: Record<RunConfigKey, RunConfigRule> = {
  popSize: {
    min: 4,
    max: 10000,
    step: 1,
    integer: true,
    message: '种群大小需为 4 ~ 10000 的整数（NSGA-II 至少 4 个个体）',
  },
  maxGen: {
    min: 1,
    max: 10000,
    step: 1,
    integer: true,
    message: '最大代数需为 1 ~ 10000 的整数',
  },
  irr: {
    min: 0,
    max: 10,
    step: 0.01,
    message: '名义年利率需在 0 ~ 10 之间',
  },
  acceleratedRatio: {
    min: 0.1,
    max: 1,
    step: 0.01,
    message: '加速工期比例需在 0.1 ~ 1 之间',
  },
  maxOffset: {
    min: 0,
    max: 365,
    step: 1,
    integer: true,
    message: '最大偏移天数需为 0 ~ 365 的整数',
  },
  accelEmissionFactor: {
    min: 1,
    max: 2,
    step: 0.01,
    message: '加速碳排系数 μ 需在 1 ~ 2 之间',
  },
  lowCarbonCostRate: {
    min: 0,
    max: 0.4,
    step: 0.01,
    message: '低碳成本系数 λ 需在 0 ~ 0.4 之间',
  },
  calibrationDurationDrop: {
    min: 0.01,
    max: 0.99,
    step: 0.01,
    message: '标定工期缩短比例需在 0.01 ~ 0.99 之间',
  },
  calibrationCostRise: {
    min: 0.01,
    max: 1,
    step: 0.01,
    message: '标定直接成本增加比例需在 0.01 ~ 1 之间',
  },
}

/** 单字段校验：返回错误文案，null 表示通过 */
export function validateRunConfigField(
  key: RunConfigKey,
  value: number | null | undefined,
): string | null {
  const rule = RUN_CONFIG_RULES[key]
  if (value === null || value === undefined || Number.isNaN(value)) return rule.message
  if (!Number.isFinite(value)) return rule.message
  if (rule.integer && !Number.isInteger(value)) return rule.message
  if (value < rule.min || value > rule.max) return rule.message
  return null
}

/** 加速成本曲线：C_D/C_0 = 截距 + 斜率·T_N/T_G */
export interface CostCurve {
  intercept: number
  slope: number
}

/** 由标定参数推导加速成本曲线的截距与斜率 */
export function deriveCostCurve(
  durationDrop: number | null | undefined,
  costRise: number | null | undefined,
): CostCurve | null {
  if (durationDrop === null || durationDrop === undefined) return null
  if (costRise === null || costRise === undefined) return null
  if (!(durationDrop > 0 && durationDrop < 1) || !(costRise > 0)) return null
  const slope = (costRise * (1 - durationDrop)) / durationDrop
  const intercept = 1 - slope
  if (intercept <= 0) return null
  return { intercept, slope }
}

/** 标定参数组合校验：直接成本增加比例需小于 r/(1-r) */
export function validateCalibrationPair(
  durationDrop: number | null | undefined,
  costRise: number | null | undefined,
): string | null {
  if (durationDrop === null || durationDrop === undefined) return null
  if (costRise === null || costRise === undefined) return null
  if (!(durationDrop > 0 && durationDrop < 1) || !(costRise > 0)) return null
  if ((costRise * (1 - durationDrop)) / durationDrop >= 1) {
    return '标定参数不成立：直接成本增加比例需小于 r/(1-r)，保证成本曲线截距为正'
  }
  return null
}

/** 整份配置校验：返回 字段 → 错误文案 的映射（空对象 = 全部通过） */
export function validateRunConfig(config: RunConfig): Partial<Record<RunConfigKey, string>> {
  const errors: Partial<Record<RunConfigKey, string>> = {}
  for (const key of Object.keys(RUN_CONFIG_RULES) as RunConfigKey[]) {
    const message = validateRunConfigField(key, config[key])
    if (message) errors[key] = message
  }
  const calibrationError = validateCalibrationPair(
    config.calibrationDurationDrop,
    config.calibrationCostRise,
  )
  if (calibrationError) errors.calibrationCostRise = calibrationError
  return errors
}
