<script setup lang="ts">
/* BaseDrawer：右抽屉 —— 遮罩、ESC 关闭、入场 translate 渐入 */
const open = defineModel<boolean>('open', { default: false })

withDefaults(defineProps<{ title?: string; width?: number }>(), { title: '', width: 420 })

function close(): void {
  open.value = false
}

function onKeydown(e: KeyboardEvent): void {
  if (e.key === 'Escape') close()
}
</script>

<template>
  <Teleport to="body">
    <Transition name="ui-drawer">
      <div v-if="open" class="ui-drawer-mask" @keydown="onKeydown" @click.self="close">
        <aside
          class="ui-drawer"
          :style="{ width: `${width}px` }"
          role="dialog"
          aria-modal="true"
          tabindex="-1"
        >
          <header class="ui-drawer__head">
            <span class="ui-drawer__title">{{ title }}</span>
            <button class="ui-drawer__close" type="button" aria-label="关闭" @click="close">
              <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5">
                <path d="M4 4l8 8M12 4l-8 8" />
              </svg>
            </button>
          </header>
          <div class="ui-drawer__body">
            <slot />
          </div>
          <footer v-if="$slots.footer" class="ui-drawer__footer">
            <slot name="footer" />
          </footer>
        </aside>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.ui-drawer-mask {
  position: fixed;
  inset: 0;
  background: rgba(8, 10, 14, 0.55);
  display: flex;
  justify-content: flex-end;
  z-index: 100;
}
.ui-drawer {
  height: 100%;
  background: var(--panel);
  border-left: 1px solid var(--line);
  display: flex;
  flex-direction: column;
  box-shadow: -8px 0 24px rgba(0, 0, 0, 0.35);
}
.ui-drawer__head {
  height: 44px;
  flex: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 14px;
  border-bottom: 1px solid var(--line);
}
.ui-drawer__title {
  font-size: 14px;
  font-weight: 600;
  color: var(--txt);
}
.ui-drawer__close {
  width: 26px;
  height: 26px;
  display: grid;
  place-items: center;
  background: transparent;
  border: none;
  border-radius: 6px;
  color: var(--txt-2);
  cursor: pointer;
  transition: background 150ms ease, color 150ms ease;
}
.ui-drawer__close:hover {
  background: var(--panel-2);
  color: var(--txt);
}
.ui-drawer__close:focus-visible {
  outline: 2px solid var(--focus);
  outline-offset: 1px;
}
.ui-drawer__body {
  flex: 1;
  overflow: auto;
  padding: 14px;
}
.ui-drawer__footer {
  flex: none;
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  padding: 12px 14px;
  border-top: 1px solid var(--line);
}
.ui-drawer-enter-active,
.ui-drawer-leave-active {
  transition: opacity 150ms ease;
}
.ui-drawer-enter-active .ui-drawer,
.ui-drawer-leave-active .ui-drawer {
  transition: transform 150ms ease;
}
.ui-drawer-enter-from .ui-drawer,
.ui-drawer-leave-to .ui-drawer {
  transform: translateX(100%);
}
</style>
