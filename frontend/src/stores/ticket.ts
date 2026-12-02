/* 工单 store：列表 / 详情 / 状态变更 / 追加（mock 分支贴合 TicketDto） */
import { defineStore } from 'pinia'
import { ref } from 'vue'
import type { TicketAppendBody, TicketDto, TicketStatusBody } from '@/api/types'
import { mockTickets } from '@/api/mock'
import { ApiClientError } from '@/api/client'
import { appendTicket, fetchTickets, updateTicketStatus } from '@/api/endpoints'

const USE_MOCK = (import.meta.env.VITE_USE_MOCK ?? 'true').toLowerCase() !== 'false'

/** mock 内存副本，使状态变更 / 追加在演示中可见 */
let mockStore: TicketDto[] = [...mockTickets.items]

export const useTicketStore = defineStore('ticket', () => {
  const tickets = ref<TicketDto[]>([])
  const total = ref(0)
  const loading = ref(false)
  const error = ref<string>('')

  function applyMockFilter(incidentId?: string) {
    const filtered = incidentId
      ? mockStore.filter((t) => t.incidentId === incidentId || t.incidentNo === incidentId || t.no === incidentId)
      : mockStore
    tickets.value = [...filtered]
    total.value = filtered.length
  }

  async function load(incidentId?: string) {
    loading.value = true
    error.value = ''
    try {
      if (USE_MOCK) {
        applyMockFilter(incidentId)
      } else {
        const page = await fetchTickets(incidentId)
        tickets.value = page.items
        total.value = page.total
      }
    } catch (e) {
      error.value = e instanceof Error ? e.message : '加载工单失败'
    } finally {
      loading.value = false
    }
  }

  /** 状态变更：POST /tickets/{id}/status {to, expectedRevision}；冲突 COMMON-1409 原样抛出 */
  async function changeStatus(id: string, body: TicketStatusBody): Promise<void> {
    if (USE_MOCK) {
      const t = mockStore.find((x) => x.id === id)
      if (!t) throw new ApiClientError(404, { code: 'COMMON-0404', message: '工单不存在' })
      if (body.expectedRevision !== t.expectedRevision) {
        throw new ApiClientError(409, { code: 'COMMON-1409', message: '他人已更新，请刷新后重试' })
      }
      const idx = mockStore.indexOf(t)
      mockStore[idx] = { ...t, status: body.to, expectedRevision: t.expectedRevision + 1, updatedAt: new Date().toLocaleString('sv-SE') }
      applyMockFilter()
      return
    }
    await updateTicketStatus(id, body)
  }

  /** 追加记录：POST /tickets/{id}/append */
  async function append(id: string, body: TicketAppendBody): Promise<void> {
    if (USE_MOCK) {
      const t = mockStore.find((x) => x.id === id)
      if (!t) throw new ApiClientError(404, { code: 'COMMON-0404', message: '工单不存在' })
      if (body.expectedRevision !== t.expectedRevision) {
        throw new ApiClientError(409, { code: 'COMMON-1409', message: '他人已更新，请刷新后重试' })
      }
      const idx = mockStore.indexOf(t)
      mockStore[idx] = {
        ...t,
        note: `${t.note}｜追加：${body.content}`,
        expectedRevision: t.expectedRevision + 1,
        updatedAt: new Date().toLocaleString('sv-SE'),
      }
      applyMockFilter()
      return
    }
    await appendTicket(id, body)
  }

  /** 拉取单条刷新（冲突后重新加载用） */
  async function refreshOne(id: string): Promise<void> {
    if (USE_MOCK) {
      applyMockFilter()
      return
    }
    const page = await fetchTickets()
    const one = page.items.find((t) => t.id === id)
    if (one) {
      const idx = tickets.value.findIndex((t) => t.id === id)
      if (idx >= 0) tickets.value[idx] = one
    }
  }

  return { tickets, total, loading, error, load, changeStatus, append, refreshOne }
})
