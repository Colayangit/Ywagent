<script setup lang="ts">
/* 对话流：按消息 parts 分发到对应形态组件 */
import UserBubble from './UserBubble.vue'
import FactPanel from './FactPanel.vue'
import ToolLine from './ToolLine.vue'
import AiText from './AiText.vue'
import CandidateList from './CandidateList.vue'
import { useSessionStore } from '@/stores/session'

const session = useSessionStore()
const emit = defineEmits<{ selectCandidate: [setId: string, index: number] }>()
</script>

<template>
  <div class="stream">
    <template v-for="msg in session.messages" :key="msg.id">
      <template v-for="(part, i) in msg.parts" :key="i">
        <UserBubble v-if="part.kind === 'user'" :who="part.who" :text="part.text" />
        <ToolLine v-else-if="part.kind === 'tool'" :tool="part.tool" />
        <FactPanel v-else-if="part.kind === 'facts'" :card="part.card" />
        <AiText
          v-else-if="part.kind === 'ai'"
          :text="part.text"
          :streaming="part.streaming"
          :citations="part.citations"
        />
        <CandidateList
          v-else-if="part.kind === 'candidates'"
          :set="part.set"
          :chosen-index="part.chosenIndex"
          :remain-ms="part.remainMs"
          @select="(id, index) => emit('selectCandidate', id, index)"
        />
      </template>
    </template>
    <p v-if="session.runNotice" role="status" class="run-notice">{{ session.runNotice }}</p>
    <div v-else-if="!session.messages.length" class="empty">发送消息开始根因分析会话</div>
  </div>
</template>

<style scoped>
.stream {
  flex: 1;
  overflow-y: auto;
  padding: 20px 24px 8px;
  display: flex;
  flex-direction: column;
  gap: 20px;
}
.empty {
  margin: auto;
  color: var(--txt-3);
  font-size: 12px;
}
.run-notice {
  margin: 0;
  color: var(--txt-2);
  font-size: 13px;
}
</style>
