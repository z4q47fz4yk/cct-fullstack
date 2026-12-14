/** 看板空间分布 / 图片打点通用条目 */
export interface SpaceBarItem {
  key: string
  name: string
  scopeType: 'block' | 'building' | 'unassigned'
  blockId: number | null
  buildingId: number | null
  emissionT: number
  stages: Record<'production' | 'transport' | 'construction', number>
  area: number | null
  intensityKg: number | null
  limitT: number | null
}

/** 跨项目横向对比条目（工期 / 成本 / 碳排放） */
export interface ProjectCompareItem {
  projectId: number
  name: string
  durationDays: number
  costWan: number
  emissionT: number
}
