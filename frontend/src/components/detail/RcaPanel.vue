<script setup lang="ts">
/* 根因结论：结论行 + 证据支持/缺失清单 + 复核按钮 */
import AppIcon from '@/components/icons/AppIcon.vue'
import type { RcaResult } from '@/api/types'
import { EVIDENCE_STATE_LABELS, labelOf } from '@/utils/labels'

const props = defineProps<{ rca: RcaResult }>()
const emit = defineEmits<{ review: [] }>()
</script>

<template>
  <div class="rcbox">
    <p class="concl">{{ props.rca.conclusion }}</p>
    <div class="verdict">
      <span class="vline"><span class="dot warn" />{{ props.rca.verdict }}</span>
      <span class="vsub">证据等级 {{ props.rca.evidenceLevel }}</span>
    </div>
    <div class="evhead">证据支持 / 缺失清单</div>
    <div class="evlist">
      <div v-for="(it, i) in props.rca.items" :key="i" class="ev-li">
        <span class="st" :class="{ miss: it.state === 'MISSING' }">{{ labelOf(EVIDENCE_STATE_LABELS, it.state) }}</span>
        <span class="nm">{{ it.name }}</span>
        <span class="d">{{ it.meta }}</span>
      </div>
    </div>
    <div class="mini-metric">
      <div class="m"><div class="k">规则</div><div class="v mono">{{ props.rca.rule }}</div></div>
      <div class="m"><div class="k">分析运行</div><div class="v mono">{{ props.rca.analysisRun }}</div></div>
    </div>
    <button class="recheck btn" @click="emit('review')"><AppIcon name="refresh" :size="13" />复核此结论</button>
  </div>
</template>

<style scoped>
.concl {
  font-size: 13.5px;
  line-height: 1.7;
  color: var(--txt-strong);
  border-left: 2px solid var(--acc);
  padding-left: 14px;
  margin-bottom: 14px;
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
.evhead {
  font-size: 12px;
  color: var(--txt-3);
  margin: 12px 0 4px;
}
.evlist {
  border-top: 1px solid var(--line);
}
.ev-li {
  display: flex;
  gap: 8px;
  padding: 7px 0;
  border-top: 1px solid var(--line);
  font-size: 12.5px;
}
.ev-li:first-of-type {
  border-top: none;
}
.st {
  width: 62px;
  flex: none;
  color: var(--ok);
  font-family: var(--font-mono);
  font-size: 12px;
}
.st.miss {
  color: var(--warn);
}
.nm {
  color: var(--txt);
}
.d {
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
.m {
  border: 1px solid var(--line);
  border-radius: 6px;
  padding: 8px 10px;
}
.m .k {
  font-size: 12px;
  color: var(--txt-3);
}
.m .v {
  color: var(--txt);
  margin-top: 2px;
  font-size: 12px;
}
.recheck {
  margin-top: 14px;
  width: 100%;
}
</style>
