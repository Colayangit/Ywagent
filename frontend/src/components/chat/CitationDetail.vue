<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import type { Citation } from '@/api/types'
import { ApiClientError } from '@/api/client'
import { fetchKnowledgeChunks } from '@/api/endpoints'
import BaseModal from '@/components/ui/BaseModal.vue'
import BaseButton from '@/components/ui/BaseButton.vue'

const props = defineProps<{ source: Citation }>()
const emit = defineEmits<{ close: [] }>()
const open = ref(false)
onMounted(() => { open.value = true })
const text = ref('')
const error = ref('')
const loading = ref(false)
const retry = ref(0)
const heading = computed(() => {
  const c = props.source
  return [c.doc_name || c.doc_id, c.version && 'v' + c.version,
    c.chunk_seq != null && '段 ' + c.chunk_seq, c.section_path || c.section,
    c.page && '第 ' + c.page + ' 页'].filter(Boolean).join(' · ')
})

watch([() => props.source, retry], async ([c], _, onCleanup) => {
  let stale = false
  onCleanup(() => { stale = true })
  error.value = text.value = ''
  loading.value = true
  try {
    if (!c.document_version_id || (c.chunk_seq == null && c.chunk_id == null)) {
      error.value = '这条历史引用缺少分段定位信息，无法获取原文。'
      return
    }
    // 平铺分段按 seq 升序。先定位预计页，再按实际序号区间二分，兼容从 0 起排和跳号。
    const size = 25
    const seq = c.chunk_seq == null ? null : Number(c.chunk_seq)
    let page = Math.max(1, Math.ceil((seq ?? 1) / size))
    let low = 1
    let high = Infinity
    while (!stale && low <= high) {
      const data = await fetchKnowledgeChunks(String(c.document_version_id), page, size)
      if (stale) return
      const items = data.items
      const hit = items.find(row => c.chunk_id != null
        ? String(row.chunkId) === String(c.chunk_id)
        : row.seq === seq)
      if (hit && String(hit.docVersionId) === String(c.document_version_id)) {
        text.value = hit.content
        if (!text.value) error.value = '该分段正文为空。'
        return
      }
      high = Math.min(high, Math.ceil(data.total / size))
      if (seq === null) {
        low = ++page
        continue
      }
      if (!items.length || seq < items[0].seq) high = Math.min(high, page - 1)
      else if (seq > items[items.length - 1].seq) low = page + 1
      else break
      page = Math.floor((low + high) / 2)
    }
    error.value = '该版本中找不到命中的分段，文档可能已重新分段。'
  } catch (e) {
    if (stale) return
    const status = e instanceof ApiClientError ? e.status : 0
    error.value = status === 403 ? '当前账号无权查看该知识库原文。'
      : status === 404 ? '该文档版本已不可用。' : '分段读取失败，请稍后重试。'
  } finally {
    if (!stale) loading.value = false
  }
}, { immediate: true })
</script>

<template>
  <BaseModal :open="open" title="命中分段" :description="heading" :width="760"
    close-on-esc close-on-backdrop @update:open="emit('close')">
    <div v-if="loading" role="status">正在读取分段正文…</div>
    <div v-else-if="error" role="alert">{{ error }}</div>
    <div v-else class="passage">{{ text }}</div>
    <template #footer>
      <BaseButton v-if="error" @click="retry++">重新读取</BaseButton>
      <BaseButton @click="emit('close')">关闭</BaseButton>
    </template>
  </BaseModal>
</template>

<style scoped>
.passage {
  max-height: 55vh;
  overflow-y: auto;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  line-height: 1.85;
  font-size: 14px;
  color: var(--txt);
}
</style>
