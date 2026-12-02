/* 真实后端端点封装（VITE_USE_MOCK=false 时由 store 调用）
 * 端点：07-接口契约 §2.0 / §3.x；错误信封经 client.ts 抛 ApiClientError */
import { request } from './client'
import type {
  IncidentListItem,
  IncidentRecordDto,
  JobDto,
  JobReconcileBody,
  PageResult,
  ReviewSubmitBody,
  TicketAppendBody,
  TicketDto,
  TicketStatusBody,
} from './types'

/* ---------- 事件 ---------- */
export function fetchIncidents(params: {
  status?: string
  business?: string
  page?: number
  pageSize?: number
}): Promise<PageResult<IncidentListItem>> {
  const q = new URLSearchParams()
  if (params.status) q.set('status', params.status)
  if (params.business) q.set('business', params.business)
  q.set('page', String(params.page ?? 1))
  q.set('page_size', String(params.pageSize ?? 20))
  return request<PageResult<IncidentListItem>>(`/api/v1/incidents?${q.toString()}`)
}

export function fetchIncident(id: string): Promise<IncidentRecordDto> {
  return request<IncidentRecordDto>(`/api/v1/incidents/${encodeURIComponent(id)}`)
}

export function submitReview(id: string, body: ReviewSubmitBody): Promise<void> {
  return request<void>(`/api/v1/incidents/${encodeURIComponent(id)}/reviews`, {
    method: 'POST',
    body,
  })
}

/* ---------- 分析运行 / 证据 / 事实卡 ---------- */
export function fetchAnalyses(incidentId: string): Promise<Array<{ runId: string; status: string }>> {
  return request(`/api/v1/incidents/${encodeURIComponent(incidentId)}/analyses`)
}

export function fetchAnalysisRun(incidentId: string, runId: string): Promise<Record<string, unknown>> {
  return request(`/api/v1/incidents/${encodeURIComponent(incidentId)}/analyses/${encodeURIComponent(runId)}`)
}

export function fetchAnalysisEvidence(incidentId: string, runId: string): Promise<Record<string, unknown>> {
  return request(
    `/api/v1/incidents/${encodeURIComponent(incidentId)}/analyses/${encodeURIComponent(runId)}/evidence`,
  )
}

export function fetchFactcard(incidentId: string, runId: string): Promise<Record<string, unknown>> {
  return request(
    `/api/v1/incidents/${encodeURIComponent(incidentId)}/analyses/${encodeURIComponent(runId)}/factcard`,
  )
}

/* ---------- 工单 ---------- */
export function fetchTickets(incidentId?: string): Promise<PageResult<TicketDto>> {
  const q = new URLSearchParams()
  if (incidentId) q.set('incident_id', incidentId)
  return request<PageResult<TicketDto>>(`/api/v1/tickets?${q.toString()}`)
}

export function fetchTicket(id: string): Promise<TicketDto> {
  return request<TicketDto>(`/api/v1/tickets/${encodeURIComponent(id)}`)
}

export function updateTicketStatus(id: string, body: TicketStatusBody): Promise<TicketDto> {
  return request<TicketDto>(`/api/v1/tickets/${encodeURIComponent(id)}/status`, {
    method: 'POST',
    body,
  })
}

export function appendTicket(id: string, body: TicketAppendBody): Promise<TicketDto> {
  return request<TicketDto>(`/api/v1/tickets/${encodeURIComponent(id)}/append`, {
    method: 'POST',
    body,
  })
}

/* ---------- 任务 ---------- */
export function fetchJobs(page = 1): Promise<PageResult<JobDto>> {
  return request<PageResult<JobDto>>(`/api/v1/jobs?page=${page}`)
}

export function fetchJob(id: string): Promise<JobDto> {
  return request<JobDto>(`/api/v1/jobs/${encodeURIComponent(id)}`)
}

export function retryJob(id: string): Promise<JobDto> {
  return request<JobDto>(`/api/v1/jobs/${encodeURIComponent(id)}/retry`, { method: 'POST' })
}

export function cancelJob(id: string): Promise<JobDto> {
  return request<JobDto>(`/api/v1/jobs/${encodeURIComponent(id)}/cancel`, { method: 'POST' })
}

export function reconcileJob(id: string, body: JobReconcileBody): Promise<JobDto> {
  return request<JobDto>(`/api/v1/jobs/${encodeURIComponent(id)}/reconcile`, {
    method: 'POST',
    body,
  })
}

/* ---------- 指标 ---------- */
export function queryMetrics(params: Record<string, string>): Promise<Record<string, unknown>> {
  const q = new URLSearchParams(params)
  return request(`/api/v1/metrics/query?${q.toString()}`)
}
