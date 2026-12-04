<script setup lang="ts">
/* 输入框：Enter 发送 / Shift+Enter 换行 */
import { ref } from 'vue'
import AppIcon from '@/components/icons/AppIcon.vue'

const emit = defineEmits<{ send: [text: string] }>()
const props = withDefaults(defineProps<{ disabled?: boolean }>(), { disabled: false })
const draft = ref('')

function onKeydown(e: KeyboardEvent) {
  if (props.disabled) return
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
    e.preventDefault()
    submit()
  }
}
function submit() {
  if (props.disabled) return
  const text = draft.value.trim()
  if (!text) return
  emit('send', text)
  draft.value = ''
}
</script>

<template>
  <div class="composer">
    <div class="comp-in">
      <AppIcon name="plus" :size="15" class="plus" />
      <textarea
        v-model="draft"
        rows="1"
        :disabled="props.disabled"
        :placeholder="props.disabled ? '运行中，可等待完成或先取消运行' : '继续追问：证据、拓扑、工单进展…'"
        @keydown="onKeydown"
      />
      <button class="comp-send focusable" title="发送" :disabled="props.disabled" @click="submit">
        <AppIcon name="send" :size="13" />
      </button>
    </div>
    <div class="comp-hint">
      <span><b>Enter</b>发送</span>
      <span><b>Shift Enter</b>换行</span>
      <span><b>Ctrl K</b>全局搜索</span>
    </div>
  </div>
</template>

<style scoped>
.composer {
  flex: none;
  border-top: 1px solid var(--line);
  padding: 12px 24px 16px;
  background: var(--panel);
}
.comp-in {
  display: flex;
  align-items: flex-end;
  gap: 10px;
  background: var(--panel-2);
  border: 1px solid var(--line);
  border-radius: 8px;
  padding: 8px 12px;
}
.comp-in:focus-within {
  border-color: var(--acc);
  box-shadow: 0 0 0 2px var(--acc-12);
}
.plus {
  color: var(--txt-3);
  margin-bottom: 2px;
}
textarea {
  flex: 1;
  background: none;
  border: none;
  outline: none;
  resize: none;
  color: var(--txt);
  font-size: 13px;
  line-height: 1.65;
}
textarea::placeholder {
  color: var(--txt-3);
}
textarea:disabled {
  cursor: not-allowed;
  opacity: 0.7;
}
.comp-send:disabled {
  background: var(--line-hi);
  cursor: not-allowed;
}
.comp-send {
  width: 28px;
  height: 28px;
  border: none;
  border-radius: 6px;
  background: var(--acc);
  color: #0e1117;
  display: grid;
  place-items: center;
  cursor: pointer;
}
.comp-send:hover {
  filter: brightness(1.08);
}
.comp-send:active {
  transform: translateY(1px);
}
.comp-hint {
  display: flex;
  gap: 14px;
  margin-top: 8px;
  font-size: 12px;
  color: var(--txt-3);
}
.comp-hint span b {
  font-family: var(--font-mono);
  font-size: 11px;
  font-weight: 400;
  color: var(--txt-2);
  border: 1px solid var(--line);
  border-radius: 4px;
  padding: 0 4px;
  margin-right: 4px;
}
</style>
