import { fmtNumber } from '@/utils/format'

/**
 * 决策工具看板通用工具
 */
export type StageKey = 'production' | 'transport' | 'construction'

export const STAGE_LABEL: Record<StageKey, string> = {
  production: '材料生产',
  transport: '运输',
  construction: '施工建造',
}

export type EnergyKind = 'water' | 'electricity' | 'biomass'

export const ENERGY_LABEL: Record<EnergyKind, string> = {
  water: '用水',
  electricity: '用电',
  biomass: '生物能',
}

/**
 * 用能类型识别：优先使用后端水电桶（water/electricity），
 * 否则按资源名称中的明确用能关键词归类（避免把「水泥」「电工」等误判）。
 */
export function energyKindOf(name: string, bucket?: string | null): EnergyKind | null {
  if (bucket === 'water') return 'water'
  if (bucket === 'electricity') return 'electricity'
  if (/(施工用水|生活用水|用水|自来水|水费|供水)/.test(name)) return 'water'
  if (/(施工用电|生活用电|用电|电费|供电)/.test(name)) return 'electricity'
  if (/(生物能|生物质|沼气|生物燃料|秸秆)/.test(name)) return 'biomass'
  return null
}

/** 参数值展示格式（敏感性分析） */
export function fmtSensitivityValue(kind: string, value: number): string {
  if (kind === 'carbon_price') return `${fmtNumber(value, 0)} 元/t`
  if (kind === 'irr') return `${fmtNumber(value * 100, 1)}%`
  return `${fmtNumber(value * 100, 2)}%`
}

export const SENSITIVITY_TITLE: Record<string, string> = {
  carbon_price: '随着碳汇价格的增加，多目标方案选择结果',
  irr: '随着资金利率的增加，多目标方案选择结果',
  management_rate: '随着年化运营管理费率的增加，多目标方案选择结果',
}
