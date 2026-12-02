<script setup lang="ts">
/* 对话页：AppShell 布局 + 对话流 + 380px 工作区，数据来自 mock SSE */
import { onMounted, onUnmounted, ref } from 'vue'
import { getToken, makeRequestId, request } from '@/api/client'
import AppShell from '@/components/layout/AppShell.vue'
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
const useMock = (import.meta.env.VITE_USE_MOCK ?? 'true').toLowerCase() !== 'false'
let handle: SseHandle | null = null
const error = ref('')
const submitting = ref(false)

onMounted(() => {
  if (!useMock) return
  incident.loadMock('INC-20261130-000143')
  handle = subscribeSse(
    {
      url: '/api/v1/messages/mock/events',
      body: { message: '订单数据库连接压力这条事件，根因初步判断是什么？帮我确认影响范围。' },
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
    { url: '/api/v1/messages/mock/events', body: { message: text } },
    (ev) => session.applySseEvent(ev),
  )
}

function subscribeRun(runId: string) {
  session.runId = runId
  session.runStatus = 'running'
  handle?.close()
  const liveHandle = subscribeSse({ url: `/api/v1/runs/${encodeURIComponent(runId)}/events` },
    (ev) => session.applySseEvent(ev))
  handle = liveHandle
  void liveHandle.done.then(() => {
    if (handle === liveHandle && session.runStatus === 'running') {
      session.runStatus = 'failed'
      error.value = '连接已中断，请重新发送消息'
    }
  })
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
    const token = getToken()
    const response = await fetch(`/api/v1/candidate-sets/${encodeURIComponent(setId)}/select`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
      body: JSON.stringify({ index }),
    })
    const result = await response.json() as { run_id?: string; message?: string }
    if (!response.ok || !result.run_id) throw new Error(result.message || '无法确认候选事件')
    session.chooseCandidate(setId, index)
    subscribeRun(result.run_id)
  } catch (err) {
    error.value = err instanceof Error ? err.message : '无法确认候选事件'
  } finally {
    submitting.value = false
  }
}

async function cancelRun() {
  if (!session.runId) return
  try {
    await request(`/api/v1/runs/${encodeURIComponent(session.runId)}/cancel`, { method: 'POST' })
  } catch (err) {
    error.value = err instanceof Error ? err.message : '无法取消运行'
  }
}
</script>

<template>
  <AppShell>
    <div class="chat">
      <div class="chat-head">
        <h1>智能对话</h1>
        <p v-if="useMock">围绕 <span class="mono">INC-20261130-000143</span> 的根因分析会话 · 分析引擎 <span class="mono">analysis_run v3</span></p>
      </div>
      <MessageStream @select-candidate="selectCandidate" />
      <button v-if="session.runId && !useMock" class="focusable" @click="runDrawerOpen = true">查看运行详情</button>
      <button v-if="session.runStatus === 'running' && session.runId && !useMock" class="focusable" @click="cancelRun">取消运行</button>
      <p v-if="error" role="alert">{{ error }}</p>
      <RunDrawer v-model:open="runDrawerOpen" :run-id="session.runId" />
      <Composer @send="onSend" />
    </div>
    <template #workspace>
      <WorkspacePanel v-if="useMock && !panelCollapsed" @collapse="panelCollapsed = true" />
    </template>
  </AppShell>
</template>

<style scoped>
.chat {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  background: var(--bg);
}
.chat-head {
  padding: 16px 24px 12px;
  border-bottom: 1px solid var(--line);
}
.chat-head h1 {
  font-size: 20px;
  font-weight: 700;
}
.chat-head p {
  font-size: 12px;
  color: var(--txt-2);
  margin-top: 2px;
}
</style>
