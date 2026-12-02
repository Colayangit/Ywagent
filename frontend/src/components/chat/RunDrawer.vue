<script setup lang="ts">
import { ref, watch } from 'vue'
import { request } from '@/api/client'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'

const open = defineModel<boolean>('open', { default: false })
const props = defineProps<{ runId: string | null }>()
interface RunDetails {
  status: string
  nodes: { nodeId: string; attempt: number; status: string; durationMs?: number }[]
  tools: { toolName: string; status: string; summaryText?: string; errorCode?: string }[]
  citations: { docId: string; docName?: string; version: string }[]
}
const details = ref<RunDetails | null>(null)
const error = ref('')

watch([open, () => props.runId], async ([visible, runId], _, onCleanup) => {
  details.value = null
  error.value = ''
  if (!visible || !runId) return
  const controller = new AbortController()
  onCleanup(() => controller.abort())
  try {
    details.value = await request<RunDetails>(`/api/v1/runs/${encodeURIComponent(runId)}`, {
      signal: controller.signal,
    })
  } catch (err) {
    if (!controller.signal.aborted) error.value = err instanceof Error ? err.message : '无法读取运行详情'
  }
})
</script>

<template>
  <BaseDrawer v-model:open="open" title="运行详情">
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-else-if="!details" role="status">正在读取运行详情…</p>
    <div v-else class="run-details">
      <p>{{ details.status }}</p>
      <section v-if="details.nodes.length">
        <h2>节点</h2>
        <ul><li v-for="node in details.nodes" :key="`${node.nodeId}-${node.attempt}`">
          {{ node.nodeId }} · {{ node.status }}<span v-if="node.durationMs != null"> · {{ node.durationMs }} ms</span>
        </li></ul>
      </section>
      <section v-if="details.tools.length">
        <h2>工具调用</h2>
        <ul><li v-for="(tool, index) in details.tools" :key="index">
          {{ tool.toolName }} · {{ tool.status }}
          <p v-if="tool.summaryText || tool.errorCode">{{ tool.summaryText || tool.errorCode }}</p>
        </li></ul>
      </section>
      <section v-if="details.citations.length">
        <h2>证据引用</h2>
        <ul><li v-for="(citation, index) in details.citations" :key="index">
          {{ citation.docName || citation.docId }} · 版本 {{ citation.version }}
        </li></ul>
      </section>
    </div>
  </BaseDrawer>
</template>

<style scoped>
.run-details { display: grid; gap: 16px; }
.run-details h2 { font-size: 14px; }
.run-details ul { padding-inline-start: 20px; }
.run-details li { margin-block: 6px; overflow-wrap: anywhere; }
</style>
