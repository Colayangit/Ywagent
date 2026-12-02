<script setup lang="ts">
/* EmptyState：空态（内联 SVG，无 emoji） */
withDefaults(defineProps<{ text?: string; hint?: string }>(), {
  text: '暂无数据',
  hint: '',
})
</script>

<template>
  <div class="empty">
    <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true">
      <path d="M4 6h16v12H4z" />
      <path d="M4 6l8 6 8-6" />
    </svg>
    <div class="empty__text">{{ text }}</div>
    <div v-if="hint" class="empty__hint">{{ hint }}</div>
    <div v-if="$slots.default" class="empty__action"><slot /></div>
  </div>
</template>

<style scoped>
.empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 40px 16px;
  color: var(--txt-3);
}
.empty__text {
  font-size: 12.5px;
  color: var(--txt-2);
}
.empty__hint {
  font-size: 12px;
}
.empty__action {
  margin-top: 4px;
}
</style>
