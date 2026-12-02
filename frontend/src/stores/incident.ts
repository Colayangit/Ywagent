import { defineStore } from 'pinia'
import { ref } from 'vue'
import type {
  IncidentDetail,
  IncidentListItem,
  IncidentRecordDto,
  PageResult,
  ReviewSubmitBody,
  TicketRow,
  TimelineEntry,
} from '@/api/types'
import { mockIncidentDetail } from '@/api/mock'
import { mockIncidentList, mockIncidentRecord } from '@/api/mock'
import { ApiClientError } from '@/api/client'
import { fetchIncident, fetchIncidents, submitReview as apiSubmitReview } from '@/api/endpoints'

const USE_MOCK = (import.meta.env.VITE_USE_MOCK ?? 'true').toLowerCase() !== 'false'

/* ---------- DTO → 视图模型映射 ---------- */
function severityTone(s: string): 'critical' | 'warning' | 'ok' | 'neutral' {
  if (s === 'CRITICAL' || s === 'HIGH') return 'critical'
  if (s === 'MEDIUM') return 'warning'
  return 'neutral'
}

function statusTone(s: string): 'ok' | 'warn' | 'sev' | 'na' {
  if (['CLOSED', 'AUTO_CLOSED', 'DONE', 'CONFIRMED_RECOVERY', 'MATCHED', 'SUCCESS'].includes(s)) return 'ok'
  if (['RECOVERING', 'PROCESSING', 'PENDING', 'EXTERNAL_OPEN', 'RUNNING'].includes(s)) return 'warn'
  if (['FAILED', 'MISMATCH'].includes(s)) return 'sev'
  return 'na'
}

function recordToDetail(dto: IncidentRecordDto): IncidentDetail {
  const timeline: TimelineEntry[] = []
  for (const ep of dto.episodes) {
    timeline.push({
      time: ep.startedAt.slice(11) || ep.startedAt,
      text: `发作 ${ep.episodeNo}`,
      sub: `${ep.note} · 状态 ${ep.status}`,
      state: ep.status === 'RECOVERING' ? 'run' : 'warn',
    })
    if (ep.endedAt) {
      timeline.push({ time: ep.endedAt.slice(11) || ep.endedAt, text: '发作结束', sub: `episode ${ep.episodeNo} 关闭`, state: 'normal' })
    }
  }
  for (const rv of dto.reviews) {
    timeline.push({
      time: rv.createdAt.slice(11) || rv.createdAt,
      text: `人工复核（${rv.reviewer}）`,
      sub: rv.actualRootCause,
      state: 'normal',
    })
  }
  timeline.sort((a, b) => a.time.localeCompare(b.time))

  const tickets: TicketRow[] = [] // 工单表由 tickets store / 后续接口填充
  const latestReview = dto.reviews[dto.reviews.length - 1]
  return {
    id: dto.bizNo,
    title: dto.title,
    severity: dto.severity,
    status: dto.status,
    statusRemain: dto.statusRemain,
    impact: dto.impact,
    asset: dto.asset,
    triggeredAt: dto.occurredAt,
    timeline,
    rca: {
      conclusion: latestReview?.actualRootCause ?? '待复核确认',
      verdict: latestReview?.actualRootCause ?? '待复核确认',
      evidenceLevel: '待分析事实卡补齐',
      items: [],
      rule: '—',
      analysisRun: '—',
    },
    tickets,
    episodes: dto.episodes.map((ep) => ({
      episodeNo: ep.episodeNo,
      start: ep.startedAt,
      end: ep.endedAt ?? '—',
      duration: ep.endedAt ? '已结束' : '进行中',
      state: { text: ep.status, tone: statusTone(ep.status) },
      note: ep.note,
    })),
    topology: { nodes: [], edges: [] },
    reviewNote: latestReview
      ? `最近复核（${latestReview.reviewer} · ${latestReview.createdAt}）：${latestReview.basis}；处置：${latestReview.disposalResult}`
      : '尚无人工复核记录，请在确认恢复前完成复核。',
    auditNote: '全部时间线与工单动作均已记录操作人与时间戳，对账以外部系统回执为准。',
  }
}

export const useIncidentStore = defineStore('incident', () => {
  const current = ref<IncidentDetail | null>(null)
  /** 详情 DTO 原始数据（expectedRevision / episodes / reviews 供复核表单与发作表使用） */
  const record = ref<IncidentRecordDto | null>(null)
  const list = ref<PageResult<IncidentListItem> | null>(null)
  const loading = ref(false)
  const error = ref<string>('')

  function loadMock(id: string) {
    record.value = { ...mockIncidentRecord, bizNo: id }
    current.value = { ...mockIncidentDetail, id }
  }

  /** 列表：GET /api/v1/incidents?status=&business=&page=&page_size= */
  async function loadList(params: { status?: string; business?: string; page?: number; pageSize?: number }) {
    loading.value = true
    error.value = ''
    try {
      if (USE_MOCK) {
        // mock：按状态简单过滤演示数据
        const filtered = mockIncidentList.items.filter(
          (it) => (!params.status || it.status === params.status) && (!params.business || it.business === params.business),
        )
        const page = params.page ?? 1
        const pageSize = params.pageSize ?? 20
        list.value = {
          items: filtered.slice((page - 1) * pageSize, page * pageSize),
          total: filtered.length,
          page,
          pageSize,
        }
      } else {
        list.value = await fetchIncidents(params)
      }
    } catch (e) {
      error.value = e instanceof Error ? e.message : '加载事件列表失败'
    } finally {
      loading.value = false
    }
  }

  /** 详情：GET /api/v1/incidents/{id}（含 episodes、状态、复核记录） */
  async function load(id: string) {
    loading.value = true
    error.value = ''
    try {
      if (USE_MOCK) {
        loadMock(id)
      } else {
        record.value = await fetchIncident(id)
        current.value = recordToDetail(record.value)
      }
    } catch (e) {
      error.value = e instanceof Error ? e.message : '加载事件详情失败'
    } finally {
      loading.value = false
    }
  }

  /** 复核提交：POST /api/v1/incidents/{id}/reviews；冲突 COMMON-1409 由调用方按错误码处理 */
  async function submitReview(id: string, body: ReviewSubmitBody): Promise<void> {
    if (USE_MOCK) {
      // mock：expectedRevision 不等于当前值时模拟 409 冲突
      if (record.value && body.expectedRevision !== record.value.expectedRevision) {
        throw new ApiClientError(409, {
          code: 'COMMON-1409',
          message: '他人已更新，请刷新后重试',
        })
      }
      if (record.value) {
        record.value = {
          ...record.value,
          expectedRevision: record.value.expectedRevision + 1,
          reviews: [
            ...record.value.reviews,
            {
              id: `REV-MOCK-${Date.now().toString(36)}`,
              reviewer: '演示值班工程师',
              actualRootCause: body.actualRootCause,
              basis: body.basis,
              disposalResult: body.disposalResult,
              createdAt: new Date().toLocaleString('sv-SE'),
            },
          ],
        }
        current.value = recordToDetail(record.value)
      }
      return
    }
    await apiSubmitReview(id, body)
  }

  return { current, record, list, loading, error, loadMock, load, loadList, submitReview }
})
