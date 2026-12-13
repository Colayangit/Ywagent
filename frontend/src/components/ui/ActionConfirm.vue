<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref } from 'vue'
import BaseButton from './BaseButton.vue'

const dialog = ref<HTMLDialogElement>()
const options = ref({ title: '', description: '', action: '', danger: false, cancel: '取消' })
let resolveChoice: ((value: boolean) => void) | undefined

function ask(title: string, description: string, action: string, danger = false, cancel = '取消'): Promise<boolean> {
  if (resolveChoice || !dialog.value) return Promise.resolve(false)
  options.value = { title, description, action, danger, cancel }
  return new Promise(resolve => {
    resolveChoice = resolve
    void nextTick(() => {
      if (resolveChoice && dialog.value) {
        dialog.value.returnValue = ''
        dialog.value.showModal()
        dialog.value.querySelector<HTMLButtonElement>('button')?.focus()
      }
    })
  })
}

function finish(confirmed: boolean) {
  const resolve = resolveChoice
  resolveChoice = undefined
  resolve?.(confirmed)
}

onBeforeUnmount(() => finish(false))
defineExpose({ ask })
</script>

<template>
  <Teleport to="body">
    <dialog ref="dialog" class="action-confirm" aria-labelledby="action-confirm-title"
      :aria-describedby="options.description ? 'action-confirm-description' : undefined" @close="finish(dialog?.returnValue === 'confirm')">
      <h2 id="action-confirm-title">{{ options.title }}</h2>
      <p v-if="options.description" id="action-confirm-description">{{ options.description }}</p>
      <footer>
        <BaseButton @click="dialog?.close()">{{ options.cancel }}</BaseButton>
        <BaseButton :type="options.danger ? 'danger' : 'primary'" @click="dialog?.close('confirm')">{{ options.action }}</BaseButton>
      </footer>
    </dialog>
  </Teleport>
</template>

<style scoped>
.action-confirm {
  position: fixed;
  inset: 0;
  margin: auto;
  box-sizing: border-box;
  width: min(420px, calc(100vw - 32px));
  max-height: calc(100dvh - 32px);
  overflow: auto;
  padding: 24px;
  color: var(--txt);
  background: var(--panel);
  border: 1px solid var(--line-hi);
  border-radius: 16px;
  box-shadow: var(--e3);
}
.action-confirm::backdrop { background: rgb(16 21 30 / 42%); }
.action-confirm h2 { margin: 0; font-size: 18px; line-height: 1.5; overflow-wrap: anywhere; }
.action-confirm p { margin: 10px 0 0; color: var(--txt-2); font-size: 14px; line-height: 1.65; }
.action-confirm footer { margin-top: 24px; display: flex; justify-content: flex-end; gap: 8px; }
</style>
