<script setup lang="ts">
/* 380px 分析工作区：根因 / 证据 / 拓扑 三标签，内容由 store 驱动 */
import { computed, ref } from 'vue'
import AppIcon from '@/components/icons/AppIcon.vue'
import TopologySvg from '@/components/detail/TopologySvg.vue'
import { useSessionStore } from '@/stores/session'
import { useIncidentStore } from '@/stores/incident'
import { EVIDENCE_STATE_LABELS, TICKET_STATUS_LABELS, labelOf } from '@/utils/labels'

const emit = defineEmits<{ collapse: [] }>()
const session = useSessionStore()
const incident = useIncidentStore()
const tab = ref<'rca' | 'evidence' | 'topo'>('rca')

const fact = computed(() => {
  for (const m of [...session.messages].reverse())
    for (const p of m.parts) if (p.kind === 'facts') return p.card
  return null
})
const rca = computed(() => incident.current?.rca ?? null)
const items = computed(() => rca.value?.items ?? [])
const topo = computed(() => incident.current?.topology ?? null)
// 结论维度 tone：CONFIRMED/MANUAL_REQUIRED 需关注，SUSPECTED 待复判，NORMAL 正常，INSUFFICIENT 未知
const conclusionTone = (c?: string | null) => {
  const k = (c ?? '').toLowerCase()
  if (k === 'confirmed') return 'sev'
  if (k === 'manual_required') return 'warn'
  if (k === 'suspected') return 'warn'
  if (k === 'normal') return 'ok'
  return 'na'
}
</script>

<template>
  <aside class="work">
    <div class="work-head">
      <button class="work-tab focusable" :class="{ on: tab === 'rca' }" @click="tab = 'rca'">根因</button>
      <button class="work-tab focusable" :class="{ on: tab === 'evidence' }" @click="tab = 'evidence'">证据</button>
      <button class="work-tab focusable" :class="{ on: tab === 'topo' }" @click="tab = 'topo'">拓扑</button>
      <button class="work-fold focusable" title="折叠" @click="emit('collapse')">
        <AppIcon name="chevronRight" :size="13" />
      </button>
    </div>
    <div class="work-body">
      <!-- 根因 -->
      <template v-if="tab === 'rca'">
        <div class="rc">
          <h4>根因结论</h4>
          <div class="verdict">
            <span class="vline"><span class="dot" :class="conclusionTone(fact?.root_cause_status.conclusion)" />{{ fact?.root_cause_status.conclusion ?? rca?.verdict ?? '—' }}</span>
            <span class="vsub">证据完整度 {{ fact?.root_cause_status.evidence_completeness ?? '—' }} · 待补采后复判</span>
          </div>
        </div>
        <div class="rc">
          <h4>证据支持 / 缺失</h4>
          <div v-for="(it, i) in items" :key="i" class="ev-li">
            <span class="st" :class="{ miss: it.state === 'MISSING' }">{{ labelOf(EVIDENCE_STATE_LABELS, it.state) }}</span>
            <span class="nm">{{ it.name }}</span>
            <span class="d">{{ it.meta }}</span>
          </div>
        </div>
        <div class="mini-metric">
          <div class="m"><div class="k">规则版本</div><div class="v">{{ rca?.rule ?? 'DB_CONNECTION_PRESSURE v2' }}</div></div>
          <div class="m"><div class="k">分析运行</div><div class="v">{{ rca?.analysisRun ?? 'analysis_run v3' }}</div></div>
        </div>
        <button class="recheck btn"><AppIcon name="refresh" :size="13" />发起人工复核</button>
      </template>

      <!-- 证据 -->
      <template v-else-if="tab === 'evidence'">
        <div class="rc" v-if="fact">
          <h4>关键指标</h4>
          <div v-for="(mt, i) in fact.metrics" :key="i" class="ev-li">
            <span class="st mono">{{ mt.metric_code }}</span>
            <span class="nm">{{ mt.value }}{{ mt.unit === 'percent' ? '%' : '' }}</span>
            <span class="d">{{ mt.at.slice(11, 19) }}</span>
          </div>
        </div>
        <div class="rc">
          <h4>证据清单</h4>
          <div v-for="(it, i) in items" :key="i" class="ev-li">
            <span class="st" :class="{ miss: it.state === 'MISSING' }">{{ labelOf(EVIDENCE_STATE_LABELS, it.state) }}</span>
            <span class="nm">{{ it.name }}</span>
            <span class="d">{{ it.meta }}</span>
          </div>
        </div>
        <div class="rc" v-if="fact">
          <h4>关联工单</h4>
          <div v-for="t in fact.tickets" :key="t.no" class="ev-li">
            <span class="st mono">{{ labelOf(TICKET_STATUS_LABELS, t.status) }}</span>
            <span class="nm mono">{{ t.no }}</span>
          </div>
        </div>
      </template>

      <!-- 拓扑 -->
      <template v-else>
        <div class="rc">
          <h4>依赖拓扑</h4>
          <TopologySvg v-if="topo" :topo="topo" compact />
        </div>
      </template>
    </div>
  </aside>
</template>

<style scoped>
.work {
  width: 380px;
  flex: none;
  background: var(--panel);
  border-left: 1px solid var(--line);
  display: flex;
  flex-direction: column;
}
.work-head {
  height: 40px;
  flex: none;
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 0 10px;
  border-bottom: 1px solid var(--line);
}
.work-tab {
  padding: 5px 12px;
  border: none;
  border-radius: 6px;
  font-size: 13px;
  background: transparent;
  color: var(--txt-2);
  cursor: pointer;
}
.work-tab:hover {
  background: var(--panel-2);
  color: var(--txt);
}
.work-tab.on {
  background: var(--acc-12);
  color: var(--acc);
}
.work-fold {
  margin-left: auto;
  color: var(--txt-3);
  cursor: pointer;
  width: 26px;
  height: 26px;
  display: grid;
  place-items: center;
  border: none;
  border-radius: 6px;
  background: transparent;
}
.work-fold:hover {
  background: var(--panel-2);
  color: var(--txt-2);
}
.work-body {
  flex: 1;
  overflow-y: auto;
  padding: 14px 16px;
}
.rc {
  margin-bottom: 16px;
}
.rc h4 {
  font-size: 14px;
  font-weight: 600;
  margin-bottom: 6px;
}
.verdict {
  background: var(--panel-2);
  border: 1px solid var(--line);
  border-radius: 6px;
  padding: 8px 10px;
  font-size: 13px;
}
.vline {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--txt);
}
.vsub {
  display: block;
  font-size: 12px;
  color: var(--txt-2);
  margin-top: 3px;
}
.ev-li {
  display: flex;
  gap: 8px;
  padding: 6px 0;
  border-top: 1px solid var(--line);
  font-size: 12.5px;
}
.ev-li:first-of-type {
  border-top: none;
}
.ev-li .st {
  width: 62px;
  flex: none;
  color: var(--ok);
  font-family: var(--font-mono);
  font-size: 12px;
}
.ev-li .st.miss {
  color: var(--warn);
}
.ev-li .nm {
  color: var(--txt);
}
.ev-li .d {
  color: var(--txt-3);
  margin-left: auto;
  font-family: var(--font-mono);
  font-size: 12px;
  white-space: nowrap;
}
.mini-metric {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
  margin-top: 12px;
}
.mini-metric .m {
  border: 1px solid var(--line);
  border-radius: 6px;
  padding: 8px 10px;
}
.mini-metric .k {
  font-size: 12px;
  color: var(--txt-3);
}
.mini-metric .v {
  font-family: var(--font-mono);
  font-size: 12px;
  color: var(--txt);
  margin-top: 2px;
}
.recheck {
  margin-top: 14px;
  width: 100%;
}
</style>
