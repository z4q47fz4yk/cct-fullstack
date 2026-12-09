/**
 * 资源用量四阶段归因（设计稿：建材生产 / 建材运输 / 施工建造 / 减碳措施）
 *
 * - 列表「阶段」列徽标、阶段 tab、新增弹窗阶段选项共用同一套口径
 * - 配色对应设计稿 tag-blue / tag-orange / tag-purple / tag-green
 */
import type { ResourceCategory } from '@/types/resource'

export type UsageStage = 'production' | 'transport' | 'construction' | 'reduction'

export const USAGE_STAGE_LABEL: Record<UsageStage, string> = {
  production: '建材生产',
  transport: '建材运输',
  construction: '施工建造',
  reduction: '减碳措施',
}

/** 阶段徽标配色（Tailwind 类，主题变量随深浅色自动适配） */
export const USAGE_STAGE_BADGE_CLS: Record<UsageStage, string> = {
  production: 'bg-primary/15 text-primary',
  transport: 'bg-warning/15 text-warning',
  construction: 'bg-purple/15 text-purple',
  reduction: 'bg-success/15 text-success',
}

/** 阶段 tab 项（「全部」+ 四阶段） */
export const USAGE_STAGE_FILTER_OPTIONS: ReadonlyArray<{
  value: UsageStage | 'all'
  label: string
}> = [
  { value: 'all', label: '全部' },
  { value: 'production', label: '建材生产' },
  { value: 'transport', label: '建材运输' },
  { value: 'construction', label: '施工建造' },
  { value: 'reduction', label: '减碳措施' },
]

/**
 * 资源 → 阶段：资源名含 减碳/减排 关键字 → 减碳措施；
 * 含 生产/运输/建造（施工） 关键字优先；否则按类别归类
 * （材料 → 建材生产，运输 → 建材运输，其余 → 施工建造）。
 */
export function usageStageOf(name: string, category: ResourceCategory | undefined): UsageStage {
  const n = name
  if (n.includes('减碳') || n.includes('减排')) return 'reduction'
  if (n.includes('生产')) return 'production'
  if (n.includes('运输')) return 'transport'
  if (n.includes('建造') || n.includes('施工')) return 'construction'
  if (category === 'material') return 'production'
  if (category === 'transport') return 'transport'
  return 'construction'
}

/**
 * 阶段 → 细分类别（活动数据列表「类别」列与下拉框的口径，按资源名关键字归类）。
 * - 建材生产：建材 / 人员
 * - 建材运输：建材运输 / 建筑垃圾运输 / 生活垃圾运输 / 渣土运输
 * - 施工建造：机械 / 用电 / 用水 / 周转材料
 * - 减碳措施：光伏
 */
export function usageSubCategoryOf(
  stage: UsageStage,
  name: string,
  category: ResourceCategory | undefined,
): string | null {
  const n = name
  switch (stage) {
    case 'production':
      if (category === 'labor' || /人工|劳务|人员|工人/.test(n)) return '人员'
      return '建材'
    case 'transport':
      if (/建筑垃圾/.test(n)) return '建筑垃圾运输'
      if (/生活垃圾|环卫/.test(n)) return '生活垃圾运输'
      if (/渣土|弃土|泥浆/.test(n)) return '渣土运输'
      return '建材运输'
    case 'construction':
      if (/模板|脚手架|周转/.test(n)) return '周转材料'
      if (/电/.test(n)) return '用电'
      if (/水/.test(n)) return '用水'
      return '机械'
    case 'reduction':
      return '光伏'
  }
}
