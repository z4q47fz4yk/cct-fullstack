<script setup lang="ts">
/**
 * 计划进度录入（设计稿菜单入口）
 *
 * 复用进度录入视图并固定「计划」口径，独立 plan_task 数据表增删改查。
 */
import ScheduleEntryView from '@/components/schedule/ScheduleEntryView.vue'

definePage({
  meta: {
    title: '计划进度录入',
    description: '计划任务编排、前置依赖与关键路径管理',
    icon: 'edit_calendar',
    showInNav: true,
    parentName: '/project/[projectId]/schedule',
    navOrder: 1,
  },
})
</script>

<template>
  <ScheduleEntryView mode="plan" />
</template>
