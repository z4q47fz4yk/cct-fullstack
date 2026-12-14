<script setup lang="ts">
/**
 * PageHead - 页面操作条
 *
 * 全站已统一移除页内大标题与灰色副标题说明（当前位置由顶栏面包屑标识）。
 * 本组件仅在传入默认插槽（操作按钮组）时渲染右对齐工具条；无插槽时不占高度。
 * title / subtitle 保留为可选兼容参数，不再渲染。
 */
defineProps<{
  title?: string
  subtitle?: string
}>()
</script>

<template>
  <div v-if="$slots.default" class="page-head justify-end">
    <div class="toolbar">
      <slot />
    </div>
  </div>
</template>
