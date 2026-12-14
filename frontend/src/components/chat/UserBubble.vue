<script setup lang="ts">
import AppIcon from '@/components/icons/AppIcon.vue'
const props = defineProps<{ who: string; text: string; attachments?: string[] }>()
</script>

<template>
  <div class="msg-user fade-in">
    <div class="mu-meta"><span class="who">{{ props.who }}</span></div>
    <div v-if="props.text" class="mu-bubble">{{ props.text }}</div>
    <ul v-if="props.attachments?.length" class="mu-files" aria-label="随消息发送的附件">
      <li v-for="(name, index) in props.attachments" :key="index" :title="name">
        <AppIcon name="doc" :size="14" />
        <span>{{ name }}</span>
      </li>
    </ul>
  </div>
</template>

<style scoped>
.msg-user {
  align-self: flex-end;
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 5px;
  max-width: min(76%, 620px);
}
.mu-meta {
  padding-right: 4px;
  font-size: 10.5px;
  letter-spacing: 0.04em;
  color: var(--txt-3);
}
.mu-bubble {
  padding: 10px 14px;
  border-radius: 15px 15px 5px 15px;
  border: 1px solid rgba(145, 168, 204, 0.3);
  background: linear-gradient(150deg, rgba(145, 168, 204, 0.2), rgba(145, 168, 204, 0.09));
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.08);
  color: var(--txt);
  font-size: 13.5px;
  line-height: 1.66;
  white-space: pre-wrap;
  word-break: break-word;
}
.mu-files {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 6px;
  max-width: 100%;
  list-style: none;
  margin: 2px 0 0;
  padding: 0;
}
.mu-files li {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  max-width: min(100%, 320px);
  padding: 5px 10px;
  border: 1px solid color-mix(in srgb, var(--acc) 22%, transparent);
  border-radius: 10px;
  background: color-mix(in srgb, var(--acc) 7%, transparent);
  color: var(--txt-2);
  font-size: 12px;
  line-height: 1.5;
}
.mu-files svg { color: var(--acc); flex: none; }
.mu-files span { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
</style>
