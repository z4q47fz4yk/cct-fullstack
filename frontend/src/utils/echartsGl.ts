/**
 * echarts-gl 懒加载器
 *
 * echarts-gl 只有 3D 帕累托图需要，且其入口会注册全部 3D 图表与组件，
 * 体积较大。这里按需加载并缓存成功的 Promise；失败时清空缓存，
 * 允许用户再次切换到 3D 视图时重试。
 */
let cached: Promise<void> | null = null

export function loadEchartsGl(): Promise<void> {
  if (!cached) {
    cached = import('echarts-gl')
      .then(() => {})
      .catch((error) => {
        cached = null
        throw error
      })
  }
  return cached
}
