<script setup lang="ts">
/**
 * 施工进度管理 - 顶级目录容器
 *
 * 两个子页（侧边栏导航）：
 * - entry-plan    计划进度录入（独立 plan_task 数据表）
 * - entry-actual  实际进度录入（默认，原施工进度管理功能）
 */
definePage({
  meta: {
    title: '施工进度管理',
    description: '计划/实际进度录入、任务编排与关键路径管理',
    icon: 'view_timeline',
    showInNav: true,
    navOrder: 2,
  },
  redirect: {
    name: '/project/[projectId]/schedule/entry-actual',
  },
})
</script>

<template>
  <RouterView />
</template>
