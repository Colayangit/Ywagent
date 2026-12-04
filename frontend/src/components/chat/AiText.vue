<script setup lang="ts">
/* AI 流式正文：text.delta 累积 + 行内 [n] 引用上标 + 来源细线区 */
import { computed } from 'vue'
import type { Citation } from '@/api/types'

const props = defineProps<{ text: string; streaming: boolean; citations: Citation[] }>()

/* 将文本按 [n] 切段，n 渲染为上标 */
const segments = computed(() => {
  const out: Array<{ ref: number | null; text: string }> = []
  const re = /\[(\d+)\]/g
  let last = 0
  let m: RegExpExecArray | null
  while ((m = re.exec(props.text))) {
    if (m.index > last) out.push({ ref: null, text: props.text.slice(last, m.index) })
    out.push({ ref: Number(m[1]), text: '' })
    last = m.index + m[0].length
  }
  if (last < props.text.length) out.push({ ref: null, text: props.text.slice(last) })
  return out
})
</script>

<template>
  <div class="ai fade-in">
    <span v-for="(seg, i) in segments" :key="i">
      <sup v-if="seg.ref !== null" class="ref">{{ `[${seg.ref}]` }}</sup>
      <template v-else>{{ seg.text }}</template>
    </span>
    <span v-if="props.streaming" class="cursor" />
    <div v-if="props.citations.length" class="srcs">
      <span v-for="(c, i) in props.citations" :key="i">
        <i>{{ `[${i + 1}]` }}</i>{{ c.doc_name || c.doc_id }} · {{ c.version }}<template v-if="c.page"> · P{{ c.page }}</template><template v-if="c.section"> · {{ c.section }}</template>
      </span>
    </div>
  </div>
</template>

<style scoped>
.ai {
  max-width: 78%;
  color: var(--txt);
  font-size: 13px;
  line-height: 1.75;
  white-space: pre-wrap;
}
.srcs {
  margin-top: 10px;
  padding-top: 8px;
  border-top: 1px solid var(--line);
  font-size: 12px;
  color: var(--txt-2);
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.srcs span i {
  font-family: var(--font-mono);
  font-size: 12px;
  font-style: normal;
  color: var(--acc);
  margin-right: 6px;
}
.ref {
  font-family: var(--font-mono);
  font-size: 12px;
  color: var(--acc);
  cursor: pointer;
  margin-left: 1px;
}
.ref:hover {
  text-decoration: underline;
}
.cursor {
  display: inline-block;
  width: 7px;
  height: 14px;
  background: var(--acc);
  vertical-align: -2px;
  margin-left: 2px;
  animation: bk 1s steps(2) infinite;
}
@keyframes bk {
  50% {
    opacity: 0;
  }
}
</style>
