<script setup lang="ts">
/* 工具执行内联一行：图标 + 名称 + 耗时 */
import AppIcon from '@/components/icons/AppIcon.vue'
import type { ToolRun } from '@/api/types'

const props = defineProps<{ tool: ToolRun }>()
function fmt(ms: number): string {
  return ms >= 1000 ? `${(ms / 1000).toFixed(1)}s` : `${ms}ms`
}
</script>

<template>
  <button class="tool fade-in focusable" :title="props.tool.summary">
    <AppIcon name="git" :size="14" />
    <span class="nm">{{ props.tool.tool_name }}</span>
    <AppIcon name="chevronDown" :size="12" />
    <span class="ms">{{ fmt(props.tool.duration_ms) }}</span>
  </button>
</template>

<style scoped>
.tool {
  display: flex;
  align-items: center;
  gap: 8px;
  max-width: 78%;
  width: fit-content;
  padding: 6px 10px;
  border: 1px solid var(--line);
  border-radius: 6px;
  color: var(--txt-2);
  font-size: 12px;
  cursor: pointer;
  background: transparent;
  text-align: left;
}
.tool:hover {
  background: var(--panel-2);
  border-color: var(--line-hi);
}
.nm {
  color: var(--txt-2);
}
.ms {
  margin-left: auto;
  font-family: var(--font-mono);
  font-size: 12px;
  color: var(--txt-3);
}
.tool :deep(svg:first-of-type) {
  color: var(--txt-3);
}
</style>
