<script setup lang="ts">
/* 详情页模板：头部（标题 + 元信息 + 操作）→ 双栏（slot: left | right）→ 附加区块（slot: below） */
withDefaults(
  defineProps<{
    title: string
    meta?: string
    backTo?: string
  }>(),
  { meta: '', backTo: '' },
)
</script>

<template>
  <div class="detail-page">
    <header class="detail-page__hero">
      <div class="detail-page__hero-main">
        <h1 class="detail-page__title">{{ title }}</h1>
        <div v-if="meta" class="detail-page__meta mono">{{ meta }}</div>
        <div class="detail-page__tags"><slot name="tags" /></div>
      </div>
      <div class="detail-page__actions"><slot name="actions" /></div>
    </header>
    <div class="detail-page__columns">
      <section class="detail-page__col">
        <slot name="left" />
      </section>
      <section class="detail-page__col">
        <slot name="right" />
      </section>
    </div>
    <slot name="below" />
  </div>
</template>

<style scoped>
.detail-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding: 28px 32px 32px;
  min-height: 100%;
}
.detail-page__hero {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  padding: 16px;
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 8px;
}
.detail-page__title {
  font-size: 28px;
  font-weight: 500;
  color: var(--txt);
}
.detail-page__meta {
  margin-top: 4px;
  font-size: 12px;
  color: var(--txt-3);
}
.detail-page__tags {
  margin-top: 8px;
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.detail-page__actions {
  display: flex;
  gap: 8px;
  flex: none;
}
.detail-page__columns {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
  align-items: start;
}
.detail-page__col {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
}
@media (max-width: 1100px) {
  .detail-page__columns {
    grid-template-columns: 1fr;
  }
}
</style>
