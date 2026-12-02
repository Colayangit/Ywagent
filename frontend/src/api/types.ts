import type { ApiError } from './client'

/** 07-接口契约 §4 SSE 事件全集（前端消费到的子集 + 透传） */
export type SseEventType =
  | 'run.started'
  | 'node.started'
  | 'node.completed'
  | 'tool.completed'
  | 'evidence.ready'
  | 'candidates.ready'
  | 'text.delta'
  | 'citations.ready'
  | 'run.completed'
  | 'run.failed'
  | 'run.canceled'
  | 'run.interrupted'
  | 'heartbeat'

export interface SseEvent {
  id: number // = sequence
  event: SseEventType
  data: Record<string, unknown>
  runId: string
  ts?: string
}

export interface FactCard {
  incident: {
    id: string
    status: string
    occurred_at: string
    biz_no: string
    title?: string
    severity?: string
    asset?: string
  }
  root_cause_status: {
    verdict: string
    evidence_level: string
    review_required: boolean
  }
  candidates: Array<{
    asset_id: string
    cause_code: string
    supporting: string[]
    missing: string[]
  }>
  impact: {
    observed: string[]
    potential: string[]
    confirmed_no: string[]
    unknown: string[]
  }
  metrics: Array<{ metric_code: string; value: number; unit: string; at: string }>
  tickets: Array<{ no: string; status: string }>
  meta: { rule_set_version: number; graph_build_id: string; analysis_version: number }
}

export interface Citation {
  doc_id: string
  version: string
  page?: number
  section?: string
}

export interface CandidateOption {
  index: number
  label: string
  summary: string
}

export interface CandidateSet {
  candidate_set_id: string
  expires_at: string
  options: CandidateOption[]
}

export interface ToolRun {
  tool_name: string
  status: string
  duration_ms: number
  summary: string
}

export type MessagePart =
  | { kind: 'user'; who: string; text: string }
  | { kind: 'tool'; tool: ToolRun }
  | { kind: 'facts'; card: FactCard }
  | { kind: 'ai'; text: string; streaming: boolean; citations: Citation[] }
  | { kind: 'candidates'; set: CandidateSet; chosenIndex: number | null; remainMs: number }

export interface ChatMessage {
  id: string
  parts: MessagePart[]
}

/* ---------- 事件详情页 ---------- */
export interface TimelineEntry {
  time: string
  text: string
  sub: string
  state: 'normal' | 'warn' | 'run'
}

export interface EvidenceItem {
  state: 'SUPPORT' | 'MISSING'
  name: string
  meta: string
}

export interface RcaResult {
  conclusion: string
  verdict: string
  evidenceLevel: string
  items: EvidenceItem[]
  rule: string
  analysisRun: string
}

export interface TicketRow {
  type: string
  no: string
  system: string
  status: { text: string; tone: 'ok' | 'warn' | 'na' }
  reconcile: { text: string; tone: 'ok' | 'warn' | 'na' }
  note: string
}

export interface EpisodeRow {
  episodeNo: string
  start: string
  end: string
  duration: string
  state: { text: string; tone: 'ok' | 'warn' | 'sev' | 'na' }
  note: string
}

export interface TopologyNode {
  id: string
  name: string
  sub: string
  tone: 'sev' | 'warn' | 'ok' | 'na'
  x: number
  y: number
}

export interface TopologyEdge {
  from: string
  to: string
  hot: boolean
}

export interface IncidentDetail {
  id: string
  title: string
  severity: 'HIGH' | 'MEDIUM' | 'LOW' | 'CRITICAL'
  status: string
  statusRemain: string
  impact: string
  asset: string
  triggeredAt: string
  timeline: TimelineEntry[]
  rca: RcaResult
  tickets: TicketRow[]
  episodes: EpisodeRow[]
  topology: { nodes: TopologyNode[]; edges: TopologyEdge[] }
  reviewNote: string
  auditNote: string
}

export type { ApiError }

/* ============================================================
 * 后端 DTO（camelCase，经 client.ts deserialize 映射自 snake_case 契约）
 * 对接 07-接口契约 §2.0 / §3.x 端点
 * ============================================================ */

export interface PageResult<T> {
  items: T[]
  total: number
  page: number
  pageSize: number
}

export type IncidentSeverity = 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW'

/** GET /api/v1/incidents 列表项 */
export interface IncidentListItem {
  id: string
  bizNo: string
  title: string
  severity: IncidentSeverity
  status: string
  business: string
  asset: string
  occurredAt: string
}

export interface IncidentEpisodeDto {
  episodeNo: string
  startedAt: string
  endedAt: string | null
  status: string
  note: string
}

export interface IncidentReviewDto {
  id: string
  reviewer: string
  actualRootCause: string
  basis: string
  disposalResult: string
  createdAt: string
}

/** GET /api/v1/incidents/{id} 详情（含 episodes、状态、复核记录） */
export interface IncidentRecordDto {
  id: string
  bizNo: string
  title: string
  severity: IncidentSeverity
  status: string
  statusRemain: string
  business: string
  asset: string
  impact: string
  occurredAt: string
  expectedRevision: number
  episodes: IncidentEpisodeDto[]
  reviews: IncidentReviewDto[]
}

/** POST /api/v1/incidents/{id}/reviews 请求体 */
export interface ReviewSubmitBody {
  actualRootCause: string
  basis: string
  disposalResult: string
  expectedRevision: number
}

/** GET /api/v1/tickets 工单项 */
export interface TicketDto {
  id: string
  no: string
  type: 'MAIN' | 'EXTERNAL' | 'APPEND'
  system: string
  status: string
  reconcileStatus: string
  note: string
  incidentId: string
  incidentNo: string
  expectedRevision: number
  updatedAt: string
}

/** POST /api/v1/tickets/{id}/status 请求体 */
export interface TicketStatusBody {
  to: string
  expectedRevision: number
}

/** POST /api/v1/tickets/{id}/append 请求体 */
export interface TicketAppendBody {
  content: string
  expectedRevision: number
}

export type JobStatus = 'PENDING' | 'RUNNING' | 'SUCCESS' | 'FAILED' | 'CANCELED'

/** GET /api/v1/jobs 任务项 */
export interface JobDto {
  id: string
  type: string
  status: JobStatus
  createdAt: string
  finishedAt: string | null
  durationMs: number | null
  error: string
  expectedRevision: number
}

/** POST /api/v1/jobs/{id}/reconcile 请求体 */
export interface JobReconcileBody {
  expectedRevision: number
  conclusion: string
  basis: string
}
