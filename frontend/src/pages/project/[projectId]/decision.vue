<script setup lang="ts">
definePage({
  meta: {
    title: '决策工具',
    description: '碳排放 · 进度 · 成本 · 多目标优化结果决策看板',
    icon: 'dashboard_customize',
    showInNav: true,
    navOrder: 5,
  },
  redirect: {
    name: '/project/[projectId]/decision/carbon',
  },
})
</script>

<template>
  <RouterView />
</template>
