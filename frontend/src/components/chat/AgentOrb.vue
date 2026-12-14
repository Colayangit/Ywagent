<script setup lang="ts">
withDefaults(defineProps<{ size?: number; state?: 'idle' | 'thinking' | 'streaming' | 'error' }>(), {
  size: 32,
  state: 'idle',
})
</script>

<template>
  <img class="agent-mark" :class="'is-' + state" src="/ops-logo.png" :width="size" :height="size" alt="" />
</template>

<style scoped>
.agent-mark { flex: none; object-fit: contain; }
.is-error { filter: grayscale(1); }
@media (prefers-reduced-motion: no-preference) {
  .is-thinking, .is-streaming { animation: breathe 1.6s ease-in-out infinite alternate; }
}
@keyframes breathe { to { opacity:.65; transform:translateY(-2px); } }
</style>
