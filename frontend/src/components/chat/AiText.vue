<script setup lang="ts">
/* AI 流式正文：Markdown 排版 + 行内 [n] 引用 + 底部来源细线
 * 普通问答保持正文排版；只有真实结构化数据才由事实卡/工作区承接。 */
import { computed, ref, watch } from 'vue'
import type { Citation } from '@/api/types'
import AgentOrb from './AgentOrb.vue'
import { renderMarkdown } from '@/utils/markdown'

const props = defineProps<{
  text: string
  streaming: boolean
  citations: Citation[]
  reasoning?: string
  reasoningLive?: boolean
}>()

const emit = defineEmits<{ cite: [source: Citation] }>()
const thinkOpen = ref(false)
watch(() => Boolean(props.reasoningLive && !props.text), live => {
  thinkOpen.value = live
}, { immediate: true })

function onBodyClick(ev: MouseEvent) {
  const button = (ev.target as HTMLElement).closest<HTMLButtonElement>('button[data-cite-n]')
  if (!button) return
  const source = props.citations[Number(button.dataset.citeN) - 1]
  if (source) emit('cite', source)
}

// 只在渲染后的普通文本中识别引用。跳过代码和链接（包括链接属性）。
const html = computed(() => renderMarkdown(props.text).replace(
  /<code\b[^>]*>[\s\S]*?<\/code>|<a\b[^>]*>[\s\S]*?<\/a>|<[^>]*>|\[[Ee]?(\d{1,3})\]/g,
  (raw, digits?: string) => {
    const n = Number(digits)
    if (!n || !props.citations[n - 1]) return raw
    return '<button class="md-ref" type="button" data-cite-n="' + n +
      '" title="查看来源 ' + n + '" aria-label="查看来源 ' + n + '">' + n + '</button>'
  },
))

/** 章节路径只取末级，避免一行过长 */
function sectionLeaf(c: Citation): string {
  const raw = (c.section_path || c.section || '').trim()
  if (!raw) return ''
  const leaf = raw.split(' / ').pop() || raw
  return leaf.length > 26 ? `${leaf.slice(0, 26)}…` : leaf
}

function metaOf(c: Citation): string {
  const parts = c.version ? [`v${c.version}`] : []
  if (c.chunk_seq != null) parts.push(`段 ${c.chunk_seq}`)
  const leaf = sectionLeaf(c)
  if (leaf) parts.push(leaf)
  if (c.page) parts.push(`P${c.page}`)
  return parts.join(' · ')
}
</script>

<template>
  <div class="ai fade-in">
    <div class="ai-head">
      <AgentOrb :size="22" :state="props.streaming ? 'streaming' : 'idle'" />
      <span class="ai-name">智能运维助手</span>
      <span v-if="props.streaming" class="ai-live"><i />生成中</span>
    </div>
    <div v-if="reasoning" class="think">
      <button class="think-toggle" type="button" :aria-expanded="thinkOpen" @click="thinkOpen = !thinkOpen">
        <svg width="14" height="14" viewBox="0 0 16 16" aria-hidden="true">
          <path d="M6 3l5 5-5 5" stroke="currentColor" fill="none" stroke-width="1.6"/>
        </svg>
        {{ reasoningLive ? '正在思考…' : '思考过程' }}
      </button>
      <div v-show="thinkOpen" class="think-body">{{ reasoning }}</div>
    </div>
    <div class="ai-text md" :class="{ streaming: streaming && text }" @click="onBodyClick" v-html="html" />
    <details v-if="citations.length" class="srcs">
      <summary class="srcs-title">参考来源 · {{ citations.length }} 条</summary>
      <button v-for="(c, index) in citations" :key="index" class="src-row"
              type="button" title="查看命中分段" @click="emit('cite', c)">
        <span class="src-idx">{{ index + 1 }}</span>
        <span class="src-doc">{{ c.doc_name || c.doc_id || '来源文档' }}</span>
        <span class="src-meta">{{ metaOf(c) }}</span>
      </button>
    </details>
  </div>
</template>

<style scoped>
.ai {
  width: 100%;
  max-width: 100%;
  color: var(--txt);
}
.ai-head {
  display: flex;
  align-items: center;
  gap: 7px;
  margin-bottom: 8px;
}
.ai-name {
  font-size: 11.5px;
  font-weight: 640;
  color: var(--txt-2);
}
.ai-live {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  margin-left: 2px;
  font-size: 10px;
  color: var(--txt-3);
}
.ai-live i {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--acc);
  animation: live 1.4s ease-in-out infinite;
}
@keyframes live {
  50% {
    opacity: 0.25;
  }
}

.think { margin-bottom: 14px; font-size: 12px; color: var(--txt-2); }
.think-toggle {
  display: inline-flex; align-items: center; gap: 5px; cursor: pointer;
  border: 0; background: transparent; color: inherit; font: inherit; padding: 4px 0;
}
.think-toggle:hover { color: var(--txt); }
.think-toggle[aria-expanded="true"] svg { transform: rotate(90deg); }
.think-body {
  margin: 6px 0 0 6px; border-left: 2px solid var(--line-hi, var(--line));
  padding: 8px 14px; background: color-mix(in srgb, var(--txt) 3%, transparent);
  border-radius: 0 8px 8px 0; white-space: pre-wrap; line-height: 1.7; overflow-wrap: anywhere;
}
.md {
  font-size: 14px;
  line-height: 1.78;
  color: var(--txt);
  overflow-wrap: anywhere;
}
.md :deep(p) {
  margin: 0 0 10px;
}
.md :deep(p:last-child) {
  margin-bottom: 0;
}
.md :deep(h3),
.md :deep(h4),
.md :deep(h5),
.md :deep(h6) {
  margin: 18px 0 8px;
  font-weight: 680;
  line-height: 1.35;
  letter-spacing: -0.015em;
  color: var(--txt);
}
.md :deep(h3) {
  font-size: 17px;
}
.md :deep(h4) {
  font-size: 15px;
}
.md :deep(h5) {
  font-size: 13.5px;
  color: var(--txt-strong);
}
.md :deep(h6) {
  font-size: 12.5px;
  color: var(--txt-2);
}
.md :deep(strong) {
  font-weight: 610;
  color: var(--txt-strong);
}
.md :deep(em) {
  color: var(--txt-strong);
}
.md :deep(a) {
  color: var(--acc);
  text-decoration: underline;
  text-decoration-color: rgba(145, 168, 204, 0.4);
  text-underline-offset: 2px;
}
.md :deep(code) {
  padding: 1px 5px;
  border-radius: 5px;
  border: 1px solid rgba(187, 188, 203, 0.14);
  background: rgba(0, 0, 0, 0.3);
  font-family: var(--font-mono);
  font-size: 0.88em;
  color: var(--txt);
}
.md :deep(pre) {
  position: relative;
  margin: 12px 0;
  padding: 13px 15px;
  border-radius: 12px;
  border: 1px solid rgba(187, 188, 203, 0.13);
  background:
    radial-gradient(100% 80% at 0% 0%, rgba(255, 255, 255, 0.045), transparent 60%),
    rgba(5, 8, 13, 0.72);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.05), 0 8px 22px rgba(0, 0, 0, 0.28);
  overflow-x: auto;
}
.md :deep(pre code) {
  padding: 0;
  border: 0;
  background: none;
  font-size: 12px;
  line-height: 1.7;
  color: var(--txt);
}
.md :deep(pre[data-lang])::before {
  content: attr(data-lang);
  position: absolute;
  top: 7px;
  right: 11px;
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: 0.1em;
  text-transform: uppercase;
  color: var(--txt-3);
}
.md :deep(ul),
.md :deep(ol) {
  margin: 6px 0 12px;
  padding-left: 20px;
}
.md :deep(li) {
  margin: 8px 0;
  padding-left: 4px;
}
.md :deep(li)::marker {
  color: var(--txt-3);
}
.md :deep(blockquote) {
  margin: 12px 0;
  padding: 8px 13px;
  border-left: 2px solid var(--line);
  border-radius: 0 8px 8px 0;
  background: var(--panel-2, rgba(145, 168, 204, 0.055));
  color: var(--txt-2);
}
.md :deep(hr) {
  margin: 18px 0;
  border: 0;
  height: 1px;
  background: linear-gradient(90deg, transparent, var(--line), transparent);
}
.md :deep(.md-table-wrap) {
  margin: 12px 0;
  overflow-x: auto;
  border-radius: 11px;
  border: 1px solid rgba(187, 188, 203, 0.12);
  background: rgba(9, 13, 19, 0.55);
}
.md :deep(table) {
  width: 100%;
  border-collapse: collapse;
  font-size: 12.5px;
}
.md :deep(th) {
  padding: 8px 12px;
  text-align: left;
  font-weight: 640;
  font-size: 11px;
  letter-spacing: 0.04em;
  color: var(--txt-2);
  background: rgba(255, 255, 255, 0.035);
  border-bottom: 1px solid rgba(187, 188, 203, 0.13);
  white-space: nowrap;
}
.md :deep(td) {
  padding: 8px 12px;
  border-bottom: 1px solid rgba(187, 188, 203, 0.07);
  color: var(--txt);
  vertical-align: top;
}
.md :deep(tr:last-child td) {
  border-bottom: 0;
}
.md :deep(tbody tr:hover td) {
  background: rgba(255, 255, 255, 0.022);
}
.md :deep(.md-ref) {
  display: inline-grid; place-items: center;
  min-width: 17px; height: 17px; padding: 0 4px; margin: 0 2px;
  border: 0; border-radius: 6px; vertical-align: 3px;
  background: color-mix(in srgb, var(--acc) 13%, transparent);
  color: var(--txt-2); font: 600 10px/1 var(--font-ui);
  cursor: pointer;
}
.md :deep(.md-ref:hover), .md :deep(.md-ref:focus-visible) {
  color: var(--txt); outline: 1px solid var(--acc);
}
.md.streaming :deep(> :last-child)::after {
  content: '';
  display: inline-block;
  width: 7px;
  height: 14px;
  margin-left: 2px;
  background: var(--acc);
  vertical-align: -2px;
  animation: bk 1s steps(2) infinite;
}
@keyframes bk {
  50% {
    opacity: 0;
  }
}

/* 来源 */
.srcs {
  margin-top: 12px;
  padding-top: 9px;
  border-top: 1px solid var(--line);
}
.srcs-title {
  color: var(--txt-2); font-size: 12px; cursor: pointer; padding: 3px 0;
}
.src-row {
  cursor: pointer; width: 100%; background: none; border: 0; text-align: left;
  display: flex;
  align-items: baseline;
  gap: 8px;
  padding: 4px 0;
  font-size: 11.5px;
  color: var(--txt-2);
  border-bottom: 1px solid rgba(187, 188, 203, 0.045);
}
.src-row:hover { background: var(--panel-2, rgba(145, 168, 204, 0.08)); }
.src-row:last-child {
  border-bottom: 0;
}
.src-idx {
  flex: none;
  display: grid;
  place-items: center;
  width: 15px;
  height: 15px;
  border-radius: 4px;
  background: rgba(145, 168, 204, 0.14);
  color: var(--txt-2);
  font-family: var(--font-mono);
  font-size: 9.5px;
}
.src-doc {
  flex: none;
  max-width: 46%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--txt);
}
.src-meta {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-family: var(--font-mono);
  font-size: 10px;
  color: var(--txt-3);
}
</style>
