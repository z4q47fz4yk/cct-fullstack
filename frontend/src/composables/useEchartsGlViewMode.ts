import { ref } from 'vue'
import type { ViewMode } from '@/composables/useParetoChart'
import { notifyError } from '@/composables/useToast'
import { loadEchartsGl } from '@/utils/echartsGl'

/**
 * 帕累托图的视图切换逻辑
 *
 * 2D 视图直接切换；3D 视图先按需加载 echarts-gl，加载完成后才更新视图模式，
 * 避免 ECharts 在扩展注册前收到 scatter3D 配置。加载失败时保留当前 2D 视图并提示，
 * 用户再次点击 3D 视图会重试。
 */
export function useEchartsGlViewMode(setViewMode: (mode: ViewMode) => void) {
  const glLoading = ref(false)
  let glReady = false
  let want3D = false

  async function selectViewMode(mode: ViewMode) {
    if (mode !== '3d') {
      want3D = false
      setViewMode(mode)
      return
    }

    want3D = true
    if (glReady) {
      setViewMode('3d')
      return
    }
    if (glLoading.value) return

    glLoading.value = true
    try {
      await loadEchartsGl()
      glReady = true
      if (want3D) setViewMode('3d')
    } catch (error) {
      console.error('echarts-gl 加载失败', error)
      if (want3D) notifyError('3D 视图加载失败，请检查网络后重试')
    } finally {
      glLoading.value = false
    }
  }

  return { glLoading, selectViewMode }
}
