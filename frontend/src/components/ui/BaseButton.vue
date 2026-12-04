<script setup lang="ts">
/* BaseButton：primary/ghost/danger 三态 + loading + disabled
 * 交互态遵循定稿 §5：hover 150ms、press 下沉 1px、焦点环 2px */
import { computed } from 'vue'

const props = withDefaults(
  defineProps<{
    type?: 'primary' | 'ghost' | 'danger'
    loading?: boolean
    disabled?: boolean
    block?: boolean
    nativeType?: 'button' | 'submit' | 'reset'
  }>(),
  { type: 'ghost', loading: false, disabled: false, block: false, nativeType: 'button' },
)

const isDisabled = computed(() => props.disabled || props.loading)
</script>

<template>
  <button
    class="ui-btn"
    :class="[`ui-btn--${type}`, { 'ui-btn--block': block }]"
    :type="nativeType"
    :disabled="isDisabled"
    :aria-busy="loading || undefined"
  >
    <span v-if="loading" class="spinner" aria-hidden="true" />
    <slot />
  </button>
</template>

<style scoped>
.ui-btn {
  height: 32px;
  padding: 0 14px;
  border-radius: 8px;
  border: 1px solid var(--line);
  background: transparent;
  color: var(--txt-2);
  font-size: 12.5px;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  white-space: nowrap;
  flex: none;
  transition:
    background 150ms ease,
    border-color 150ms ease,
    color 150ms ease;
}
.ui-btn:hover:not(:disabled) {
  background: var(--panel-2);
  border-color: var(--line-hi);
  color: var(--txt);
}
.ui-btn:active:not(:disabled) {
  transform: translateY(1px);
}
.ui-btn:focus-visible {
  outline: 2px solid var(--focus);
  outline-offset: 1px;
}
.ui-btn:disabled {
  cursor: not-allowed;
  opacity: 0.5;
}
.ui-btn--primary {
  background: var(--acc);
  border-color: var(--acc);
  color: #0e1117;
  font-weight: 500;
}
.ui-btn--primary:hover:not(:disabled) {
  filter: brightness(1.08);
  background: var(--acc);
  border-color: var(--acc);
  color: #0e1117;
}
.ui-btn--danger {
  border-color: var(--sev);
  color: var(--sev);
}
.ui-btn--danger:hover:not(:disabled) {
  background: var(--sev-bg);
  border-color: var(--sev);
  color: var(--sev);
}
.ui-btn--block {
  width: 100%;
}
.spinner {
  width: 12px;
  height: 12px;
  flex: none;
  border-radius: 50%;
  border: 1.5px solid currentcolor;
  border-top-color: transparent;
  animation: ui-btn-spin 1s linear infinite;
}
@keyframes ui-btn-spin {
  to {
    transform: rotate(360deg);
  }
}
</style>
