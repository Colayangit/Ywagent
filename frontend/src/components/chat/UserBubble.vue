<script setup lang="ts">
/* 用户消息气泡（右侧） */
const props = defineProps<{ who: string; text: string }>()
</script>

<template>
  <div class="msg-user fade-in">
    <div class="who">{{ props.who }}</div>
    {{ props.text }}
  </div>
</template>

<style scoped>
.msg-user {
  align-self: flex-end;
  max-width: 64%;
  background: var(--panel-2);
  border: 1px solid var(--line);
  border-radius: 8px;
  padding: 9px 14px;
  color: var(--txt);
}
.who {
  font-size: 12px;
  color: var(--txt-3);
  margin-bottom: 2px;
}
</style>
