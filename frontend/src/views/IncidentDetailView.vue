<script setup lang="ts">
/* M1-FE-01 · 事件详情页（详情模板实装）：
 * 头部（标题 / 严重度 / 状态 StatusTag / 操作：确认恢复 · 转入对话 · 复核）
 * 左侧发作时间线（Timeline 复用）｜右侧根因结论与证据清单（RcaPanel 复用）
 * 下方工单表 TicketTable / 发作表 EpisodeTable / 复核说明
 * 数据：incident store 加载；mock 分支用演示数据（对照 设计图/dev-详情页.png） */
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AppShell from '@/components/layout/AppShell.vue'
import AppIcon from '@/components/icons/AppIcon.vue'
import DetailPageTemplate from '@/views/templates/DetailPageTemplate.vue'
import Timeline from '@/components/detail/Timeline.vue'
import RcaPanel from '@/components/detail/RcaPanel.vue'
import TopologySvg from '@/components/detail/TopologySvg.vue'
import TicketTable from '@/components/detail/TicketTable.vue'
import EpisodeTable from '@/components/detail/EpisodeTable.vue'
import ReviewDrawer from '@/components/detail/ReviewDrawer.vue'
import StatusTag from '@/components/ui/StatusTag.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import ErrorState from '@/components/ui/ErrorState.vue'
import { useIncidentStore } from '@/stores/incident'
import { useTicketStore } from '@/stores/ticket'
import type { TicketRow } from '@/api/types'

const route = useRoute()
const router = useRouter()
const incident = useIncidentStore()
const tickets = useTicketStore()

const reviewOpen = ref(false)
const detailId = computed(() => String(route.params.id))

function severityTone(s: string): 'critical' | 'warning' | 'ok' | 'neutral' {
  if (s === 'CRITICAL' || s === 'HIGH') return 'critical'
  if (s === 'MEDIUM') return 'warning'
  return 'neutral'
}
function statusTone(s: string): 'ok' | 'warning' | 'critical' | 'neutral' {
  if (['CLOSED', 'AUTO_CLOSED', 'CONFIRMED_RECOVERY'].includes(s)) return 'ok'
  if (['RECOVERING', 'PROCESSING'].includes(s)) return 'warning'
  if (['FAILED'].includes(s)) return 'critical'
  return 'neutral'
}

function load(): void {
  void incident.load(detailId.value)
  // 关联工单：真实模式 GET /tickets?incident_id=；mock 分支按事件过滤
  void tickets.load(detailId.value)
}

onMounted(load)

function goChat(): void {
  void router.push('/')
}

function confirmRecovery(): void {
  // 确认恢复经复核表单提交（携带 actualRootCause / basis / disposalResult + expected_revision）
  reviewOpen.value = true
}

/* 工单表数据源：优先 tickets store（真实模式 /tickets?incident_id=），回退详情内嵌工单（mock） */
const TICKET_TYPE_TEXT: Record<string, string> = { MAIN: '主单', EXTERNAL: '外部单', APPEND: '追加记录' }
const RECONCILE_TEXT: Record<string, string> = { NA: '—', MATCHED: '已对账', MISMATCH: '不一致' }
function tTone(s: string): 'ok' | 'warn' | 'na' {
  if (['DONE', 'EXTERNAL_CLOSED', 'MATCHED'].includes(s)) return 'ok'
  if (['PROCESSING', 'EXTERNAL_OPEN'].includes(s)) return 'warn'
  return 'na'
}
const ticketRows = computed<TicketRow[]>(() => {
  if (tickets.tickets.length > 0) {
    return tickets.tickets.map((t) => ({
      type: TICKET_TYPE_TEXT[t.type] ?? t.type,
      no: t.no,
      system: t.system,
      status: { text: t.status, tone: tTone(t.status) },
      reconcile: { text: RECONCILE_TEXT[t.reconcileStatus] ?? t.reconcileStatus, tone: tTone(t.reconcileStatus) },
      note: t.note,
    }))
  }
  return incident.current?.tickets ?? []
})
</script>

<template>
  <AppShell>
    <div class="detail-page-wrap">
      <ErrorState v-if="incident.error && !incident.current" :text="incident.error" @retry="load" />
      <DetailPageTemplate
        v-else-if="incident.current"
        :title="incident.current.title"
        :meta="`${incident.current.id} · 业务 ${incident.record?.business ?? '—'} · 资产 ${incident.current.asset} · 触发 ${incident.current.triggeredAt}`"
      >
        <template #tags>
          <StatusTag :tone="severityTone(incident.current.severity)" :text="incident.current.severity" />
          <StatusTag
            :tone="statusTone(incident.current.status)"
            :text="incident.current.statusRemain ? `${incident.current.status}（确认窗剩 ${incident.current.statusRemain}）` : incident.current.status"
          />
          <span class="impact-line">影响范围 {{ incident.current.impact }}</span>
        </template>
        <template #actions>
          <BaseButton @click="reviewOpen = true"><AppIcon name="refresh" :size="13" />复核</BaseButton>
          <BaseButton @click="goChat"><AppIcon name="chat" :size="13" />转入对话</BaseButton>
          <BaseButton type="primary" @click="confirmRecovery"><AppIcon name="check" :size="13" />确认恢复</BaseButton>
        </template>

        <template #left>
          <h2 class="sec">事件时间线<span class="n">{{ incident.current.timeline.length }} 条 · 含告警归并与建单</span></h2>
          <Timeline :entries="incident.current.timeline" />
        </template>

        <template #right>
          <h2 class="sec">根因结论</h2>
          <RcaPanel :rca="incident.current.rca" @review="reviewOpen = true" />
        </template>

        <template #below>
          <section v-if="incident.current.topology.nodes.length > 0" class="below-sec">
            <h2 class="sec">依赖拓扑<span class="n">单色系 · 状态点标注受限深</span></h2>
            <TopologySvg :topo="incident.current.topology" />
          </section>

          <section class="below-sec">
            <h2 class="sec">关联工单<span class="n">主单 / 外部单 / 追加记录 / 对账</span></h2>
            <TicketTable :rows="ticketRows" />
          </section>

          <section class="below-sec">
            <h2 class="sec">发作记录<span class="n">episode 归并视图</span></h2>
            <EpisodeTable :rows="incident.current.episodes" />
          </section>

          <section class="below-sec review">
            <p><b>复核说明</b>{{ incident.current.reviewNote }}</p>
            <p><b>审计</b>{{ incident.current.auditNote }}</p>
          </section>
        </template>
      </DetailPageTemplate>

      <ReviewDrawer v-model:open="reviewOpen" :incident-id="detailId" />
    </div>
    <template #workspace><span /></template>
  </AppShell>
</template>

<style scoped>
.detail-page-wrap {
  flex: 1;
  min-width: 0;
  overflow-y: auto;
  background: var(--bg);
}
h2.sec {
  font-size: 14px;
  font-weight: 600;
  margin-bottom: 12px;
  display: flex;
  align-items: center;
  gap: 8px;
}
h2.sec .n {
  color: var(--txt-3);
  font-weight: 400;
  font-size: 12px;
}
.impact-line {
  font-size: 12px;
  color: var(--txt-2);
}
.below-sec {
  padding: 4px 0 18px;
  border-top: 1px solid var(--line);
}
.below-sec:first-child {
  border-top: none;
}
.below-sec :deep(.topo-wrap) {
  max-width: 720px;
}
.review {
  font-size: 12px;
  color: var(--txt-2);
  line-height: 1.8;
}
.review b {
  color: var(--txt-2);
  font-weight: 600;
  margin-right: 6px;
}
.review p {
  margin-bottom: 4px;
}
</style>
