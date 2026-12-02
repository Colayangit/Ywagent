<script setup lang="ts">
/* StatusTag：语义色状态标签（色点 + 文字）。
 * 红线：语义色仅状态；彩色胶囊一行 ≤2（由使用方控制布局） */
import { computed } from 'vue'

const props = withDefaults(defineProps<{ tone?: 'critical' | 'warning' | 'ok' | 'neutral'; text: string }>(), {
  tone: 'neutral',
})

const cls = computed(() => {
  switch (props.tone) {
    case 'critical':
      return 'sev'
    case 'warning':
      return 'warn'
    case 'ok':
      return 'ok'
    default:
      return 'na'
  }
})
</script>

<template>
  <span class="pill" :class="cls">
    <span class="dot" :class="cls" aria-hidden="true" />
    {{ text }}
  </span>
</template>
