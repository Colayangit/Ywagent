<script setup lang="ts">
/* 事实卡：左侧 2px 强调色竖线 + 两列键值扁平分区 */
import type { FactCard } from '@/api/types'
import { INCIDENT_STATUS_LABELS, SEVERITY_LABELS, labelOf } from '@/utils/labels'

const props = defineProps<{ card: FactCard }>()
const sevTone = (s?: string) =>
  s === 'CRITICAL' || s === 'HIGH' ? 'sev' : s === 'MEDIUM' || s === 'WARNING' ? 'warn' : 'ok'
</script>

<template>
  <div class="fact fade-in">
    <h3>事实确认</h3>
    <div class="sec">
      <div class="st">事件</div>
      <dl class="kv">
        <dt>事件编号</dt><dd><span class="mono">{{ props.card.incident.biz_no }}</span></dd>
        <dt>标题</dt><dd>{{ props.card.incident.title ?? '—' }}</dd>
        <dt>严重度</dt>
        <dd><span class="dot" :class="sevTone(props.card.incident.severity)" /><span :class="`txt-${sevTone(props.card.incident.severity)}`">{{ labelOf(SEVERITY_LABELS, props.card.incident.severity) }}</span></dd>
        <dt>状态</dt><dd><span class="dot warn" />{{ labelOf(INCIDENT_STATUS_LABELS, props.card.incident.status) }}</dd>
        <dt>资产</dt><dd><span class="mono">{{ props.card.incident.asset }}</span></dd>
      </dl>
    </div>
    <div class="sec">
      <div class="st">影响范围</div>
      <dl class="kv">
        <dt>已观测</dt><dd><span class="dot sev" />{{ props.card.impact.observed.join(' · ') || '—' }}</dd>
        <dt>潜在</dt><dd><span class="dot na" />{{ props.card.impact.potential.join(' · ') || '—' }}</dd>
      </dl>
    </div>
    <div class="sec">
      <div class="st">关键指标</div>
      <dl class="kv">
        <template v-for="m in props.card.metrics" :key="m.metric_code">
          <dt>{{ m.metric_code }}</dt>
          <dd>峰值 <span class="mono txt-sev">{{ m.value }}%</span>（阈值 90）</dd>
        </template>
      </dl>
    </div>
  </div>
</template>

<style scoped>
.fact {
  border-left: 2px solid var(--acc);
  padding: 2px 0 2px 16px;
  max-width: 78%;
}
h3 {
  font-size: 14px;
  font-weight: 600;
  margin-bottom: 8px;
}
.sec {
  margin-bottom: 12px;
}
.sec:last-child {
  margin-bottom: 0;
}
.st {
  font-size: 12px;
  color: var(--txt-3);
  margin-bottom: 4px;
}
.kv {
  display: grid;
  grid-template-columns: 112px 1fr;
  row-gap: 5px;
  column-gap: 16px;
}
.kv dt {
  font-size: 12px;
  color: var(--txt-3);
}
.kv dd {
  font-size: 13px;
  color: var(--txt-strong);
}
.kv dd .mono {
  color: var(--txt-2);
}
.dot {
  margin-right: 6px;
}
.txt-sev {
  color: var(--sev);
}
.txt-warn {
  color: var(--warn);
}
</style>
