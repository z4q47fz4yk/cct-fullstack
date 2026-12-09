/* 结构形式（下拉选项） */
export const STRUCTURE_TYPE_OPTIONS = ['钢结构', '混凝土结构', '木结构', '砌体结构'] as const

/**
 * 建筑类型（二级下拉）：
 * - 公共建筑带二级分类（办公/商业/教育/旅馆/文化/体育建筑），选中值存二级项；
 * - 居住建筑 / 工业建筑无二级分类，选中值存一级项本身。
 */
export interface BuildingTypeGroup {
  label: string
  options: readonly string[]
}

export const BUILDING_TYPE_GROUPS: readonly BuildingTypeGroup[] = [
  {
    label: '公共建筑',
    options: ['办公建筑', '商业建筑', '教育建筑', '旅馆建筑', '文化建筑', '体育建筑'],
  },
  { label: '居住建筑', options: [] },
  { label: '工业建筑', options: [] },
]

/* 建筑分类（按层数/高度划分） */
export const BUILDING_CATEGORY_OPTIONS = ['多层', '高层', '超高层'] as const

export const SAFETY_LEVEL_OPTIONS = ['一级', '二级', '三级'] as const

export const FOUNDATION_LEVEL_OPTIONS = ['甲级', '乙级', '丙级'] as const

export const PILE_FOUNDATION_LEVEL_OPTIONS = ['甲级', '乙级', '丙级'] as const

export const FIRE_RESISTANCE_LEVEL_OPTIONS = ['一级', '二级', '三级', '四级'] as const

export const SEISMIC_INTENSITY_OPTIONS = ['6度', '7度', '8度', '9度'] as const

export const WATERPROOF_LEVEL_OPTIONS = ['一级', '二级', '三级', '四级'] as const
