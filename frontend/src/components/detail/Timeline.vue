<script setup lang="ts">
/* 时间线：节点 + hairline 纵线 + 时间 mono */
import type { TimelineEntry } from '@/api/types'

const props = defineProps<{ entries: TimelineEntry[] }>()
</script>

<template>
  <div class="tl">
    <div v-for="(ev, i) in props.entries" :key="i" class="ev" :class="ev.state">
      <span class="t mono">{{ ev.time }}</span><span class="tx">{{ ev.text }}</span>
      <div class="sub">{{ ev.sub }}</div>
    </div>
  </div>
</template>

<style scoped>
.tl {
  position: relative;
  padding-left: 20px;
}
.tl::before {
  content: '';
  position: absolute;
  left: 5px;
  top: 8px;
  bottom: 8px;
  width: 1px;
  background: var(--line);
}
.ev {
  position: relative;
  padding: 5px 0;
}
.ev::before {
  content: '';
  position: absolute;
  left: -19px;
  top: 13px;
  width: 9px;
  height: 9px;
  border-radius: 50%;
  background: var(--bg);
  border: 1.5px solid var(--line-hi);
}
.ev.run::before {
  border-color: var(--acc);
  background: var(--acc);
}
.ev.warn::before {
  border-color: var(--sev);
}
.t {
  font-family: var(--font-mono);
  font-size: 12px;
  color: var(--txt-3);
  margin-right: 10px;
}
.tx {
  color: var(--txt);
}
.sub {
  font-size: 12px;
  color: var(--txt-2);
  margin-top: 1px;
}
.timer {
  font-family: var(--font-mono);
  font-size: 12px;
  color: var(--acc);
}
</style>
