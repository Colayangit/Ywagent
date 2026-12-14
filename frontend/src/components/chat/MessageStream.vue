<script setup lang="ts">
/* 对话流：按消息 parts 分发到对应形态组件；空态给出真实能力问句
 * 渲染原则：普通问答是 Markdown 正文；只有真实结构化数据（事实卡/候选）才卡片化。 */
import type { Citation } from '@/api/types'
import { computed, nextTick, ref, watch } from 'vue'
import UserBubble from './UserBubble.vue'
import FactPanel from './FactPanel.vue'
import ToolLine from './ToolLine.vue'
import AiText from './AiText.vue'
import CandidateList from './CandidateList.vue'
import AgentOrb from './AgentOrb.vue'
import { useSessionStore } from '@/stores/session'

const session = useSessionStore()
const emit = defineEmits<{
  selectCandidate: [setId: string, index: number]
  cite: [source: Citation]
}>()
const streamEl = ref<HTMLElement | null>(null)

/** 最后一条 AI 文本长度：流式增量时也触发滚动 */
const lastTextLen = computed(() => {
  const last = session.messages.at(-1)
  return last?.parts.reduce((n, p) => n + (p.kind === 'ai' ? p.text.length + (p.reasoning?.length ?? 0) : 0), 0) ?? 0
})
const noticeLen = computed(() => session.runNotice.length)

/** 运行中且还没有任何流式正文：显示球体思考态，而不是空白等待 */
const thinking = computed(() => {
  if (session.runStatus !== 'running') return false
  const last = session.messages.at(-1)
  const streaming = last?.parts.some((p) => p.kind === 'ai' && p.streaming && (p.text.length > 0 || p.reasoningLive))
  return !streaming
})

watch([() => session.messages.length, lastTextLen, noticeLen], async () => {
  const el = streamEl.value
  if (!el) return
  const nearBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 180
  if (!nearBottom) return
  await nextTick()
  el.scrollTop = el.scrollHeight
})

</script>

<template>
  <div ref="streamEl" class="stream" :class="{ 'is-empty': !session.messages.length }" role="log" aria-live="polite">
    <div class="stream-body" :class="{ 'is-empty': !session.messages.length }">
      <template v-if="session.messages.length">
        <template v-for="msg in session.messages" :key="msg.id">
          <template v-for="(part, i) in msg.parts" :key="i">
            <UserBubble v-if="part.kind === 'user'" :who="part.who" :text="part.text" :attachments="part.attachments" />
            <ToolLine v-else-if="part.kind === 'tool'" :tool="part.tool" />
            <FactPanel v-else-if="part.kind === 'facts'" :card="part.card" />
            <AiText
              v-else-if="part.kind === 'ai'"
              :text="part.text"
              :streaming="part.streaming"
              :citations="part.citations"
              :reasoning="part.reasoning"
              :reasoning-live="part.reasoningLive"
              @cite="emit('cite', $event)"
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

        <div v-if="thinking" class="thinking" role="status">
          <AgentOrb :size="20" state="thinking" />
          <span>正在检索证据并组织回答…</span>
        </div>

        <p v-if="session.runNotice" role="status" class="run-notice" :class="session.runNoticeTone">
          {{ session.runNotice }}
        </p>
      </template>

      <div v-else-if="session.runStatus !== 'running'" class="welcome">
        <AgentOrb :size="96" />
        <h1>你好，我是智能运维助手</h1>
      </div>
    </div>
  </div>
</template>

<style scoped>
.stream {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 26px 26px 10px;
  overscroll-behavior: contain;
}
/* 空态：欢迎区与输入岛组成一条居中竖列（输入岛在 ChatView 中紧随其后）。
 * margin-top:auto 与输入岛的 margin-bottom:auto 平分剩余空间，
 * 因此欢迎区多高都不会被输入岛压住。 */
.stream.is-empty {
  flex: none;
  margin-top: auto;
  padding: 18px 26px 8px;
  overflow: visible;
}
.stream-body {
  display: flex;
  flex-direction: column;
  gap: 18px;
  width: 100%;
  max-width: 880px;
  min-height: 100%;
  margin: 0 auto;
}
.stream-body.is-empty {
  min-height: 0;
  justify-content: flex-start;
  padding-top: 0;
}

.run-notice {
  margin: 0;
  padding-left: 12px;
  border-left: 2px solid var(--line-strong);
  color: var(--txt-2);
  font-size: 12.5px;
  line-height: 1.6;
}
.run-notice.warn {
  border-color: var(--warn);
  color: var(--warn);
}
.run-notice.error {
  border-color: var(--sev);
  color: var(--sev);
}

/* 思考态：球体 + 一句话，不伪造进度百分比 */
.thinking {
  display: flex;
  align-items: center;
  gap: 10px;
  color: var(--txt-3);
  font-size: 12px;
  animation: thinking-in 0.35s var(--ease-premium) both;
}
@keyframes thinking-in {
  from {
    opacity: 0;
    transform: translateY(4px);
  }
  to {
    opacity: 1;
    transform: none;
  }
}

.welcome {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 20px;
  margin-bottom: clamp(4px, 1.6vh, 22px);
}
.welcome h1 {
  margin: 0;
  color: var(--txt);
  font: 500 clamp(27px, 2.4vw, 38px)/1.4 var(--font-ui);
  letter-spacing: -.025em;
}
@media (max-width: 900px) {
  .stream { padding: 18px 14px 8px; }
  .welcome { flex-direction: column; gap: 12px; }
  .welcome h1 { font-size: clamp(20px, 5.6vw, 26px); }
}
@media (max-height: 600px) {
  .welcome img { width: 60px; height: 60px; }
}
</style>
