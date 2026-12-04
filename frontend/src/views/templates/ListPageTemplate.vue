<script setup lang="ts">
/* 列表页模板：筛选栏 + 表格（默认插槽）+ 分页 */
import { computed } from 'vue'

const props = withDefaults(
  defineProps<{
    title: string
    total?: number
    page?: number
    pageSize?: number
    loading?: boolean
  }>(),
  { total: 0, page: 1, pageSize: 20, loading: false },
)

const emit = defineEmits<{ 'update:page': [page: number] }>()

const totalPages = computed(() => Math.max(1, Math.ceil(props.total / props.pageSize)))

function go(p: number): void {
  if (p < 1 || p > totalPages.value || p === props.page) return
  emit('update:page', p)
}
</script>

<template>
  <div class="list-page">
    <header class="list-page__head">
      <h1 class="list-page__title">{{ title }}</h1>
      <slot name="actions" />
    </header>
    <div class="list-page__filters">
      <slot name="filters" />
    </div>
    <div class="list-page__body" :class="{ 'is-loading': loading }">
      <slot />
    </div>
    <footer class="list-page__pager">
      <span class="list-page__total">共 {{ total }} 条 · 第 {{ page }}/{{ totalPages }} 页</span>
      <div class="list-page__pager-btns">
        <button class="pager-btn" type="button" :disabled="page <= 1" @click="go(page - 1)">上一页</button>
        <button class="pager-btn" type="button" :disabled="page >= totalPages" @click="go(page + 1)">下一页</button>
      </div>
    </footer>
  </div>
</template>

<style scoped>
.list-page {
  display: flex;
  flex-direction: column;
  gap: 20px;
  padding: 28px 32px 32px;
  min-height: 100%;
}
.list-page__head {
  display: flex;
  align-items: center;
  gap: 12px;
}
.list-page__title {
  font-size: 28px;
  line-height: 1.15;
  font-weight: 500;
  color: var(--txt);
}
.list-page__filters {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.list-page__body {
  flex: 1;
  transition: opacity 150ms ease;
}
.list-page__body.is-loading {
  opacity: 0.6;
}
.list-page__pager {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.list-page__total {
  font-size: 12px;
  color: var(--txt-3);
  font-family: var(--font-mono);
}
.list-page__pager-btns {
  display: flex;
  gap: 8px;
}
.pager-btn {
  height: 26px;
  padding: 0 12px;
  border-radius: 8px;
  border: 1px solid var(--line);
  background: transparent;
  color: var(--txt-2);
  font-size: 12px;
  cursor: pointer;
  transition: background 150ms ease, color 150ms ease;
}
.pager-btn:hover:not(:disabled) {
  background: var(--panel-2);
  color: var(--txt);
}
.pager-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}
</style>
