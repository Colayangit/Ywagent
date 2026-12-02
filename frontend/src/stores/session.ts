import { defineStore } from 'pinia'
import { ref } from 'vue'
import type {
  CandidateSet,
  ChatMessage,
  Citation,
  FactCard,
  MessagePart,
  SseEvent,
  ToolRun,
} from '@/api/types'

export const useSessionStore = defineStore('session', () => {
  const sessionId = ref<string | null>(null)
  const runId = ref<string | null>(null)
  const runStatus = ref<'idle' | 'running' | 'completed' | 'failed' | 'canceled'>('idle')
  const messages = ref<ChatMessage[]>([])
  const candidateSet = ref<CandidateSet | null>(null)
  const chosenCandidateIndex = ref<number | null>(null)
  const runNotice = ref('')
  let runMessageStart = 0

  function ensureAiPart(): { msg: ChatMessage; part: Extract<MessagePart, { kind: 'ai' }> } {
    const last = messages.value.at(-1)
    if (last && last.parts.at(-1)?.kind === 'ai' && (last.parts.at(-1) as { streaming?: boolean }).streaming) {
      const part = last.parts.at(-1) as Extract<MessagePart, { kind: 'ai' }>
      return { msg: last, part }
    }
    const msg: ChatMessage = {
      id: `ai-${messages.value.length + 1}`,
      parts: [{ kind: 'ai', text: '', streaming: true, citations: [] }],
    }
    messages.value.push(msg)
    return { msg, part: msg.parts[0] as Extract<MessagePart, { kind: 'ai' }> }
  }

  function pushPart(part: MessagePart) {
    messages.value.push({ id: `msg-${messages.value.length + 1}`, parts: [part] })
  }

  function sendUser(text: string) {
    pushPart({ kind: 'user', who: '值班工程师 · 王工', text })
    runStatus.value = 'running'
  }

  /** 处理单条 SSE 事件 → 更新会话状态 */
  function applySseEvent(ev: SseEvent) {
    runId.value = ev.runId
    const d = ev.data
    switch (ev.event) {
      case 'run.started':
        runMessageStart = messages.value.length
        runNotice.value = ''
        runStatus.value = 'running'
        break
      case 'tool.completed':
        pushPart({
          kind: 'tool',
          tool: {
            tool_name: d.tool_name as string,
            status: d.status as string,
            duration_ms: d.duration_ms as number,
            summary: d.summary as string,
          },
        })
        break
      case 'evidence.ready':
        pushPart({ kind: 'facts', card: d.fact_card as FactCard })
        break
      case 'text.delta': {
        const { part } = ensureAiPart()
        part.text += d.text as string
        break
      }
      case 'citations.ready': {
        const { part } = ensureAiPart()
        part.citations = d.citations as Citation[]
        part.streaming = false
        break
      }
      case 'candidates.ready':
        candidateSet.value = {
          candidate_set_id: d.candidate_set_id as string,
          expires_at: d.expires_at as string,
          options: d.options as CandidateSet['options'],
        }
        chosenCandidateIndex.value = null
        pushPart({
          kind: 'candidates',
          set: candidateSet.value,
          chosenIndex: null,
          remainMs: Math.max(0, (Date.parse(candidateSet.value.expires_at) || Date.now()) - Date.now()),
        })
        break
      case 'run.completed':
        runStatus.value = 'completed'
        {
          const last = messages.value.at(-1)
          if (last) for (const p of last.parts) if (p.kind === 'ai') p.streaming = false
        }
        break
      case 'run.failed':
      case 'run.interrupted':
        runStatus.value = 'failed'
        finishStreaming()
        runNotice.value = ev.event === 'run.interrupted' ? '本次运行已中断' : '本次运行失败'
        break
      case 'run.canceled':
        runStatus.value = 'canceled'
        finishStreaming()
        if (d.reason === 'PERMISSION_REVOKED') {
          messages.value.splice(runMessageStart)
          candidateSet.value = null
          chosenCandidateIndex.value = null
          runNotice.value = '访问权限已撤销，本次运行已中断'
        }
        break
      default:
        break
    }
  }

  function finishStreaming() {
    for (const message of messages.value.slice(runMessageStart)) {
      for (const part of message.parts) if (part.kind === 'ai') part.streaming = false
    }
  }

  /** 直接灌入工具行（供本地补齐展示） */
  function addTools(tools: ToolRun[]) {
    for (const t of tools) pushPart({ kind: 'tool', tool: t })
  }

  function chooseCandidate(setId: string, index: number) {
    chosenCandidateIndex.value = index
    for (const message of messages.value) {
      for (const part of message.parts) {
        if (part.kind === 'candidates' && part.set.candidate_set_id === setId) part.chosenIndex = index
      }
    }
  }

  function reset() {
    messages.value = []
    candidateSet.value = null
    chosenCandidateIndex.value = null
    runMessageStart = 0
    runNotice.value = ''
    runStatus.value = 'idle'
    sessionId.value = null
    runId.value = null
  }

  return {
    sessionId,
    runId,
    runStatus,
    runNotice,
    messages,
    candidateSet,
    chosenCandidateIndex,
    sendUser,
    applySseEvent,
    addTools,
    chooseCandidate,
    reset,
  }
})
