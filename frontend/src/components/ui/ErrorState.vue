<script setup lang="ts">
/* ErrorState：错误态 + 重试按钮 */
import BaseButton from './BaseButton.vue'

withDefaults(
  defineProps<{
    text?: string
    detail?: string
    requestId?: string
    retrying?: boolean
    retryText?: string
  }>(),
  { text: '加载失败', detail: '', requestId: '', retrying: false, retryText: '重试' },
)

const emit = defineEmits<{ retry: [] }>()
</script>

<template>
  <div class="error-state" role="alert">
    <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true">
      <circle cx="12" cy="12" r="9" />
      <path d="M12 7.5v5.5M12 16.2v.3" />
    </svg>
    <div class="error-state__text">{{ text }}</div>
    <div v-if="detail" class="error-state__detail">{{ detail }}</div>
    <div v-if="requestId" class="error-state__req mono">request_id: {{ requestId }}</div>
    <BaseButton type="ghost" :loading="retrying" @click="emit('retry')">{{ retryText }}</BaseButton>
  </div>
</template>

<style scoped>
.error-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 40px 16px;
  color: var(--sev);
}
.error-state__text {
  font-size: 12.5px;
  color: var(--txt);
}
.error-state__detail,
.error-state__req {
  font-size: 12px;
  color: var(--txt-3);
  max-width: 480px;
  text-align: center;
}
</style>
