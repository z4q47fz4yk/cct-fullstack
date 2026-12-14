<script setup lang="ts">
/**
 * 实际进度录入（设计稿菜单入口）
 *
 * 原「施工进度管理」界面，复用进度录入视图并固定「实际」口径。
 */
import ScheduleEntryView from '@/components/schedule/ScheduleEntryView.vue'

definePage({
  meta: {
    title: '实际进度录入',
    description: '实际任务编排、前置依赖与关键路径管理',
    icon: 'edit_note',
    showInNav: true,
    parentName: '/project/[projectId]/schedule',
    navOrder: 2,
  },
})
</script>

<template>
  <ScheduleEntryView mode="actual" />
</template>
