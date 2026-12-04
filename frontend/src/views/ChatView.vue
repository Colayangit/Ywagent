<script setup lang="ts">
/* 对话页：对话流 + 运行工作区，真实模式使用智能体运行 API
 * M2-FE-01：流式输出 / 事实卡 / 引用 / 候选选择 / 取消
 * M2-FE-03：断线自动续传 + 手动继续接收 + 撤权中断表现 */
import { onMounted, onUnmounted, ref } from 'vue'
import { getToken, makeRequestId, request } from '@/api/client'
import { cancelRun as cancelRunApi, selectCandidateSet } from '@/api/endpoints'
import WorkspacePanel from '@/components/layout/WorkspacePanel.vue'
import MessageStream from '@/components/chat/MessageStream.vue'
import Composer from '@/components/chat/Composer.vue'
import RunDrawer from '@/components/chat/RunDrawer.vue'
import { useSessionStore } from '@/stores/session'
import { useIncidentStore } from '@/stores/incident'
import { subscribeSse, type SseHandle } from '@/composables/useSse'

const session = useSessionStore()
const incident = useIncidentStore()
const panelCollapsed = ref(false)
const runDrawerOpen = ref(false)
const useMock = (import.meta.env.VITE_USE_MOCK ?? 'false').toLowerCase() === 'true'
let handle: SseHandle | null = null
let subscribeGen = 0
const error = ref('')
const submitting = ref(false)
const resuming = ref(false)
const disconnected = ref(false)

onMounted(() => {
  if (!useMock) return
  incident.loadMock('INC-20261130-000143')
  handle = subscribeSse(
    {
      url: '/api/v1/messages/mock/events',
      body: { message: '订单数据库连接压力这条事件，根因初步判断是什么？帮我确认影响范围。' },
      onStatus: (s) => session.setConnection(s === 'open' ? 'open' : s === 'retrying' ? 'retrying' : s === 'closed' ? 'done' : 'connecting'),
    },
    (ev) => session.applySseEvent(ev),
  )
})
onUnmounted(() => handle?.close())

async function onSend(text: string) {
  if (!useMock) {
    if (submitting.value || session.runStatus === 'running') return
    error.value = ''
    submitting.value = true
    try {
      const result = await request<{ runId: string; conversationId: string }>('/api/v1/assistants/default/messages', {
        method: 'POST',
        body: { message: text, clientMessageId: makeRequestId(), conversationId: session.sessionId ?? undefined },
      })
      if (!result.runId) throw new Error('无法读取运行标识')
      session.sessionId = result.conversationId
      session.sendUser(text)
      subscribeRun(result.runId)
    } catch (err) {
      error.value = err instanceof Error ? err.message : '无法发送消息'
    } finally {
      submitting.value = false
    }
    return
  }
  handle?.close()
  session.reset()
  session.sendUser(text)
  handle = subscribeSse(
    {
      url: '/api/v1/messages/mock/events',
      body: { message: text },
      onStatus: (s) => session.setConnection(s === 'open' ? 'open' : s === 'retrying' ? 'retrying' : s === 'closed' ? 'done' : 'connecting'),
    },
    (ev) => session.applySseEvent(ev),
  )
}

function subscribeRun(runId: string, opts: { resume?: boolean; cursor?: number } = {}) {
  const gen = ++subscribeGen
  if (opts.resume) session.runStatus = 'running'
  else session.beginRun(runId)
  disconnected.value = false
  handle?.close()
  const liveHandle = subscribeSse(
    {
      url: `/api/v1/runs/${encodeURIComponent(runId)}/events`,
      lastEventId: opts.cursor,
      onResumeNeeded: (hint) => {
        if (gen !== subscribeGen) return
        if (hint === 'BUFFER_EXPIRED') {
          disconnected.value = true
          error.value = '事件缓冲已过期，无法继续接收，请重新发送问题'
        }
      },
      onStatus: (state) => {
        if (gen !== subscribeGen) return
        if (state === 'open') {
          session.setConnection('open')
          disconnected.value = false
          resuming.value = false
        } else if (state === 'retrying') {
          session.setConnection('retrying')
        } else if (state === 'closed') {
          session.setConnection(session.runStatus === 'running' ? 'offline' : 'done')
        } else {
          session.setConnection('connecting')
        }
      },
    },
    (ev) => {
      if (gen !== subscribeGen) return
      resuming.value = false
      disconnected.value = false
      session.applySseEvent(ev)
    },
    (err) => {
      if (gen !== subscribeGen) return
      if (session.runStatus === 'running') {
        error.value = err instanceof Error ? `事件流异常：${err.message}` : '事件流异常'
      }
    },
  )
  handle = liveHandle
  void liveHandle.done.then(() => {
    if (gen !== subscribeGen) return
    if (session.runStatus === 'running') {
      disconnected.value = true
      session.setConnection('offline')
    }
  })
}

/** 手动继续接收：从已收到的最大 sequence 之后续传 */
function resumeRun() {
  if (!session.runId || resuming.value) return
  resuming.value = true
  error.value = ''
  subscribeRun(session.runId, { resume: true, cursor: session.lastSequence || undefined })
}

async function selectCandidate(setId: string, index: number) {
  if (useMock) {
    session.chooseCandidate(setId, index)
    return
  }
  if (submitting.value || session.runStatus === 'running') return
  submitting.value = true
  error.value = ''
  try {
    const result = await selectCandidateSet(setId, index)
    session.chooseCandidate(setId, index)
    if (result.runId) subscribeRun(result.runId)
    else session.runNotice = '该候选已处理，无需重复确认'
  } catch (err) {
    error.value = err instanceof Error ? err.message : '无法确认候选事件'
  } finally {
    submitting.value = false
  }
}

async function cancelRun() {
  if (!session.runId || session.cancelRequested) return
  session.cancelRequested = true
  try {
    await cancelRunApi(session.runId)
  } catch (err) {
    session.cancelRequested = false
    error.value = err instanceof Error ? err.message : '无法取消运行'
  }
}
</script>

<template>
  <div class="chat-layout">
    <div class="chat">
      <div class="chat-head">
        <h1>新建对话</h1>
        <p v-if="useMock">智能体将根据问题自动调用问答、检索、文本生成和根因分析能力</p>
        <p v-else>直接描述问题，智能体会自动选择知识检索、图谱查询或根因分析工具</p>
      </div>

      <div v-if="!useMock && session.runId" class="run-bar">
        <span class="run-state" :class="session.runStatus">
          <i />
          {{ session.runStatus === 'running' ? '运行中' : session.runStatus === 'completed' ? '已完成'
            : session.runStatus === 'canceled' ? '已取消' : session.runStatus === 'failed' ? '失败' : '' }}
        </span>
        <span v-if="session.connectionState === 'retrying'" class="conn">连接中断，正在自动续传…</span>
        <span v-else-if="disconnected" class="conn warn">连接已断开</span>
        <span v-else-if="session.connectionState === 'open'" class="conn ok">实时接收中</span>
        <button
          v-if="disconnected && session.runStatus === 'running'"
          class="bar-btn focusable"
          :disabled="resuming"
          @click="resumeRun"
        >
          {{ resuming ? '连接中…' : '继续接收' }}
        </button>
        <button class="bar-btn focusable" @click="runDrawerOpen = true">查看运行详情</button>
        <button
          v-if="session.runStatus === 'running'"
          class="bar-btn danger focusable"
          :disabled="session.cancelRequested"
          @click="cancelRun"
        >
          {{ session.cancelRequested ? '正在停止…' : '取消运行' }}
        </button>
      </div>

      <MessageStream @select-candidate="selectCandidate" />
      <p v-if="error" role="alert" class="chat-error">{{ error }}</p>
      <RunDrawer v-model:open="runDrawerOpen" :run-id="session.runId" />
      <Composer :disabled="session.runStatus === 'running' || submitting" @send="onSend" />
    </div>
    <WorkspacePanel v-if="useMock && !panelCollapsed" @collapse="panelCollapsed = true" />
  </div>
</template>

<style scoped>
.chat-layout {
  flex: 1;
  min-height: 0;
  display: flex;
}
.chat {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  background: var(--bg);
}
.chat-head {
  padding: 24px 28px 16px;
  border-bottom: 1px solid var(--line);
}
.chat-head h1 {
  font-size: 24px;
  font-weight: 500;
}
.chat-head p {
  font-size: 12px;
  color: var(--txt-2);
  margin-top: 2px;
}
.run-bar {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 8px 24px;
  border-bottom: 1px solid var(--line);
  font-size: 12px;
  color: var(--txt-2);
  flex-wrap: wrap;
}
.run-state {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.run-state i {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--txt-3);
}
.run-state.running i {
  background: var(--acc);
  animation: pulse 1.4s ease-in-out infinite;
}
.run-state.completed i {
  background: var(--ok, #4ade80);
}
.run-state.failed i {
  background: var(--sev);
}
.run-state.canceled i {
  background: var(--warn);
}
@keyframes pulse {
  50% { opacity: 0.35; }
}
.conn {
  color: var(--txt-2);
}
.conn.ok {
  color: var(--txt-3);
}
.conn.warn {
  color: var(--warn);
}
.bar-btn {
  padding: 2px 9px;
  border: 1px solid var(--line);
  border-radius: 6px;
  background: transparent;
  color: var(--txt-2);
  font-size: 12px;
  cursor: pointer;
}
.bar-btn:hover {
  border-color: var(--line-hi);
  color: var(--txt);
}
.bar-btn:disabled {
  opacity: 0.55;
  cursor: default;
}
.bar-btn.danger:hover {
  border-color: var(--sev);
  color: var(--sev);
}
.chat-error {
  margin: 0;
  padding: 6px 24px;
  color: var(--sev);
  font-size: 12px;
}
@media (max-width: 1180px) {
  .chat-layout :deep(.workspace) { display: none; }
}
</style>
