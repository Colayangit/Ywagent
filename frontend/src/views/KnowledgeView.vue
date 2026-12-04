<script setup lang="ts">
/* M3-04 知识库工作台：文档管道状态 / 上传与重试 / 三类失效之一的下架 /
 * Wiki 同步源（新建·编辑·启停·同步）/ 已复核案例入库。
 * 后端：core/api/v1/knowledge.py + core/modules/knowledge/service.py */
import { computed, onMounted, reactive, ref } from 'vue'
import ListPageTemplate from '@/views/templates/ListPageTemplate.vue'
import BaseTable, { type TableColumn } from '@/components/ui/BaseTable.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseInput from '@/components/ui/BaseInput.vue'
import StatusTag from '@/components/ui/StatusTag.vue'
import EmptyState from '@/components/ui/EmptyState.vue'
import ErrorState from '@/components/ui/ErrorState.vue'
import {
  COMMON_STATUS_LABELS,
  DOC_STATUS_LABELS,
  KNOWLEDGE_GRADE_LABELS,
  KNOWLEDGE_GRADE_OPTIONS,
  KNOWLEDGE_STATUS_LABELS,
  labelOf,
} from '@/utils/labels'
import {
  createKnowledgeSet,
  createWikiSource,
  deprecateKnowledgeDocument,
  downloadKnowledgeAttachment,
  fetchChunkOptions,
  fetchDocumentChunkConfig,
  fetchKnowledgeDocuments,
  fetchKnowledgeSets,
  fetchWikiSources,
  ingestReviewCase,
  reprocessKnowledgeDocument,
  searchKnowledge,
  setWikiSourceStatus,
  syncWikiSource,
  updateDocumentChunkConfig,
  updateKnowledgeSet,
  updateWikiSource,
  uploadKnowledgeDocument,
} from '@/api/endpoints'
import type {
  ChunkConfigDetailDto,
  ChunkConfigDto,
  ChunkOptionsDto,
  KnowledgeDocumentRowDto,
  KnowledgeSearchResultDto,
  KnowledgeSetDto,
  WikiSourceDto,
} from '@/api/types'

const docs = ref<KnowledgeDocumentRowDto[]>([])
const pageTitle = '知识库'
const total = ref(0)
const page = ref(1)
const pageSize = 20
const loading = ref(false)
const error = ref('')
const notice = ref('')
const statusFilter = ref('')
const actingId = ref<number | null>(null)

const sets = ref<KnowledgeSetDto[]>([])
const activeKsId = ref<number | null>(null)
const sources = ref<WikiSourceDto[]>([])
const sourceError = ref('')
const syncingId = ref<number | null>(null)

function message(e: unknown, fallback: string): string {
  return e instanceof Error ? e.message : fallback
}

function fmt(value: string | null): string {
  return value ? value.replace('T', ' ').slice(0, 19) : '—'
}

function tone(status: string): 'ok' | 'warning' | 'neutral' | 'critical' {
  if (status === 'PUBLISHED' || status === 'ACTIVE') return 'ok'
  if (status === 'FAILED' || status === 'MANUAL_REVIEW') return 'critical'
  if (status === 'DEPRECATED' || status === 'DISABLED') return 'neutral'
  return 'warning'
}

async function loadDocs(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    const res = await fetchKnowledgeDocuments({
      page: page.value,
      pageSize,
      status: statusFilter.value || undefined,
      knowledgeSetId: activeKsId.value ?? undefined,
    })
    docs.value = res.items
    total.value = res.total
  } catch (e) {
    error.value = message(e, '知识文档加载失败')
  } finally {
    loading.value = false
  }
}

async function loadSources(): Promise<void> {
  sourceError.value = ''
  try {
    const res = await fetchWikiSources(1, 50)
    sources.value = res.items
  } catch (e) {
    sourceError.value = message(e, 'Wiki 同步源加载失败')
  }
}

async function loadSets(): Promise<void> {
  try {
    sets.value = await fetchKnowledgeSets()
    if (activeKsId.value && !sets.value.some((s) => Number(s.ksId) === activeKsId.value)) {
      activeKsId.value = null
    }
    if (!searchKsIds.value.length) searchKsIds.value = sets.value.map((s) => s.ksId)
  } catch {
    sets.value = []
  }
}

/* ---------- 知识库目录（knowledge_set：分类/分级 + 整库授权） ---------- */
const ksOpen = ref(false)
const ksEditing = ref<KnowledgeSetDto | null>(null)
const ksSaving = ref(false)
const ksError = ref('')
const ksForm = reactive({ name: '', category: '', grade: 'INTERNAL' })

function selectKs(id: number | null): void {
  activeKsId.value = id
  page.value = 1
  if (id) uploadKs.value = String(id)
  void loadDocs()
}

function openKsCreate(): void {
  ksEditing.value = null
  Object.assign(ksForm, { name: '', category: '', grade: 'INTERNAL' })
  ksError.value = ''
  ksOpen.value = true
}

function openKsEdit(s: KnowledgeSetDto): void {
  ksEditing.value = s
  Object.assign(ksForm, {
    name: s.name,
    category: s.category ?? '',
    grade: s.grade ?? 'INTERNAL',
  })
  ksError.value = ''
  ksOpen.value = true
}

async function saveKs(): Promise<void> {
  ksError.value = ''
  const name = ksForm.name.trim()
  if (!name) {
    ksError.value = '请填写知识库名称'
    return
  }
  ksSaving.value = true
  try {
    if (ksEditing.value) {
      await updateKnowledgeSet(ksEditing.value.ksId, {
        name,
        category: ksForm.category.trim() || null,
        grade: ksForm.grade,
        expectedRevision: ksEditing.value.revision,
      })
      notice.value = `知识库「${name}」已更新`
    } else {
      const created = await createKnowledgeSet({
        name,
        category: ksForm.category.trim() || null,
        grade: ksForm.grade,
      })
      notice.value = `知识库「${created.name}」已创建，并已为你授予整库访问权限`
      activeKsId.value = created.ksId
      uploadKs.value = String(created.ksId)
    }
    ksOpen.value = false
    await loadSets()
    await loadDocs()
  } catch (e) {
    ksError.value = message(e, '保存失败')
  } finally {
    ksSaving.value = false
  }
}

function ksNames(ids?: number[]): string {
  if (!ids || !ids.length) return '—'
  return ids.map((id) => ksName(Number(id))).join('、')
}

async function loadAll(): Promise<void> {
  await Promise.all([loadDocs(), loadSources(), loadSets()])
}
onMounted(loadAll)

const columns: TableColumn[] = [
  { key: 'title', title: '标题' },
  { key: 'docType', title: '类型', width: '80px' },
  { key: 'ksIds', title: '知识库', width: '180px' },
  { key: 'docStatus', title: '文档状态', width: '100px' },
  { key: 'versionStatus', title: '版本状态', width: '130px' },
  { key: 'processStep', title: '步骤', width: '80px', mono: true },
  { key: 'errorSummary', title: '最近错误', width: '220px' },
  { key: 'publishedAt', title: '发布时间', width: '170px', mono: true },
  { key: 'actions', title: '操作', width: '260px' },
]

const sourceColumns: TableColumn[] = [
  { key: 'name', title: '名称' },
  { key: 'baseUrl', title: '地址' },
  { key: 'spaceKey', title: '空间', width: '110px' },
  { key: 'knowledgeSetIds', title: '同步到知识库', width: '180px' },
  { key: 'status', title: '状态', width: '100px' },
  { key: 'cursor', title: '水位', width: '170px', mono: true },
  { key: 'lastSyncAt', title: '最近同步', width: '170px', mono: true },
  { key: 'lastError', title: '最近错误', width: '220px' },
  { key: 'actions', title: '操作', width: '260px' },
]

/* ---------- 上传（三步：分段模式 → 文件 → 确认） ---------- */
const uploadOpen = ref(false)
const uploadStep = ref(1)
const uploadFile = ref<File | null>(null)
const uploadTitle = ref('')
const uploadKs = ref('')
const uploadBusy = ref(false)
const uploadError = ref('')

const chunkOptions = ref<ChunkOptionsDto | null>(null)
const chunkForm = reactive<ChunkConfigDto>({
  mode: 'PARENT_CHILD',
  separatorPreset: 'PARAGRAPH',
  separator: '\n\n',
  chunkSize: 128,
  overlap: 0,
  parentSize: 512,
})
const customSeparator = ref('')

async function loadChunkOptions(): Promise<void> {
  if (chunkOptions.value) return
  try {
    chunkOptions.value = await fetchChunkOptions()
    applyDefaults(chunkOptions.value.defaults)
  } catch {
    /* 选项接口失败时保留本地默认值，不阻断上传 */
  }
}

function applyDefaults(cfg: ChunkConfigDto): void {
  Object.assign(chunkForm, cfg)
  const preset = chunkOptions.value?.separatorPresets.find(
    (p) => p.value === cfg.separatorPreset,
  )
  if (cfg.separatorPreset === 'CUSTOM') customSeparator.value = cfg.separator
  else if (preset) chunkForm.separator = preset.separator
}

function onSeparatorChange(): void {
  const preset = chunkOptions.value?.separatorPresets.find(
    (p) => p.value === chunkForm.separatorPreset,
  )
  if (chunkForm.separatorPreset === 'CUSTOM') {
    chunkForm.separator = customSeparator.value || '\n\n'
  } else if (preset) {
    chunkForm.separator = preset.separator
  }
}

function onCustomSeparator(): void {
  if (chunkForm.separatorPreset !== 'CUSTOM') return
  chunkForm.separator = customSeparator.value || '\n\n'
}

const modeLabel = computed(
  () => chunkOptions.value?.modes.find((m) => m.value === chunkForm.mode)?.label ?? '父子分段',
)
const separatorLabel = computed(
  () =>
    chunkOptions.value?.separatorPresets.find((p) => p.value === chunkForm.separatorPreset)
      ?.label ?? '按段落（空行）',
)
const chunkSummary = computed(() => {
  const base = `${modeLabel.value} · ${separatorLabel.value} · 每段 ≤ ${chunkForm.chunkSize} 字`
  return chunkForm.overlap > 0 ? `${base} · 重叠 ${chunkForm.overlap} 字` : base
})

function openUpload(): void {
  uploadOpen.value = true
  uploadStep.value = 1
  uploadFile.value = null
  uploadTitle.value = ''
  uploadKs.value = activeKsId.value
    ? String(activeKsId.value)
    : (sets.value[0] ? String(sets.value[0].ksId) : '')
  uploadError.value = ''
  void loadChunkOptions()
}

function nextUploadStep(): void {
  uploadError.value = ''
  if (uploadStep.value === 1) {
    if (chunkForm.chunkSize < 32 || chunkForm.chunkSize > 4096) {
      uploadError.value = '每段字数需在 32 ~ 4096 之间'
      return
    }
    if (chunkForm.overlap < 0 || chunkForm.overlap > Math.floor(chunkForm.chunkSize / 2)) {
      uploadError.value = `重叠字数不能超过每段字数的一半（≤ ${Math.floor(chunkForm.chunkSize / 2)}）`
      return
    }
    onCustomSeparator()
  }
  if (uploadStep.value === 2 && !uploadFile.value) {
    uploadError.value = '请选择文件'
    return
  }
  uploadStep.value = Math.min(3, uploadStep.value + 1)
}

function prevUploadStep(): void {
  uploadError.value = ''
  uploadStep.value = Math.max(1, uploadStep.value - 1)
}

function pickFile(event: Event): void {
  const input = event.target as HTMLInputElement
  uploadFile.value = input.files && input.files.length ? input.files[0] : null
}

function parseIds(raw: string): number[] {
  return raw
    .split(/[,，\s]+/)
    .map((v) => Number(v.trim()))
    .filter((v) => Number.isInteger(v) && v > 0)
}

/** 上传向导：勾选/取消挂载知识集（内部仍以逗号串提交） */
function toggleUploadKs(ksId: number): void {
  const ids = parseIds(uploadKs.value)
  const next = ids.includes(ksId) ? ids.filter((i) => i !== ksId) : [...ids, ksId]
  uploadKs.value = next.join(',')
}

function ksName(id: number): string {
  return sets.value.find((s) => Number(s.ksId) === id)?.name ?? `#${id}`
}

async function doUpload(): Promise<void> {
  uploadError.value = ''
  if (!uploadFile.value) {
    uploadError.value = '请选择文件'
    uploadStep.value = 2
    return
  }
  uploadBusy.value = true
  try {
    const out = await uploadKnowledgeDocument(uploadFile.value, {
      title: uploadTitle.value.trim() || undefined,
      knowledgeSetIds: parseIds(uploadKs.value),
      chunkConfig: { ...chunkForm, separator: chunkForm.separator || '\n\n' },
    })
    notice.value = `已上传：版本 #${out.docVersionId}（${out.status}），${chunkSummary.value}`
    uploadOpen.value = false
    await loadDocs()
  } catch (e) {
    uploadError.value = message(e, '上传失败')
  } finally {
    uploadBusy.value = false
  }
}

/* ---------- 分段配置查看 / 重切 ---------- */
const chunkOpen = ref(false)
const chunkTarget = ref<KnowledgeDocumentRowDto | null>(null)
const chunkDetail = ref<ChunkConfigDetailDto | null>(null)
const chunkBusy = ref(false)
const chunkError = ref('')
const EDITABLE_STATUSES = ['FAILED', 'MANUAL_REVIEW', 'INDEX_STALE']
const chunkEditable = computed(
  () => !!chunkDetail.value && EDITABLE_STATUSES.includes(chunkDetail.value.status),
)

async function openChunkConfig(row: KnowledgeDocumentRowDto): Promise<void> {
  chunkOpen.value = true
  chunkTarget.value = row
  chunkDetail.value = null
  chunkError.value = ''
  chunkBusy.value = true
  try {
    await loadChunkOptions()
    const detail = await fetchDocumentChunkConfig(row.docVersionId)
    chunkDetail.value = detail
    applyDefaults(detail.chunkConfig)
  } catch (e) {
    chunkError.value = message(e, '读取分段配置失败')
  } finally {
    chunkBusy.value = false
  }
}

async function saveChunkConfig(): Promise<void> {
  if (!chunkTarget.value) return
  chunkError.value = ''
  uploadError.value = ''
  if (chunkForm.chunkSize < 32 || chunkForm.chunkSize > 4096) {
    chunkError.value = '每段字数需在 32 ~ 4096 之间'
    return
  }
  if (chunkForm.overlap > Math.floor(chunkForm.chunkSize / 2)) {
    chunkError.value = `重叠字数不能超过每段字数的一半（≤ ${Math.floor(chunkForm.chunkSize / 2)}）`
    return
  }
  onCustomSeparator()
  chunkBusy.value = true
  try {
    await updateDocumentChunkConfig(chunkTarget.value.docVersionId, {
      ...chunkForm,
      separator: chunkForm.separator || '\n\n',
    })
    notice.value = `已更新「${chunkTarget.value.title}」的分段配置，正在重新切分`
    chunkOpen.value = false
    await loadDocs()
  } catch (e) {
    chunkError.value = message(e, '保存分段配置失败')
  } finally {
    chunkBusy.value = false
  }
}

/* ---------- 文档操作 ---------- */
async function reprocess(row: KnowledgeDocumentRowDto): Promise<void> {
  actingId.value = row.docVersionId
  try {
    const out = await reprocessKnowledgeDocument(row.docId)
    notice.value = `已重新入队，从 ${String(out.fromStep ?? '—')} 步骤续跑`
    await loadDocs()
  } catch (e) {
    error.value = message(e, '重试失败')
  } finally {
    actingId.value = null
  }
}

async function deprecate(row: KnowledgeDocumentRowDto): Promise<void> {
  if (!window.confirm(`确认下架「${row.title}」？下架后立即不可检索（向量异步清理）。`)) return
  actingId.value = row.docVersionId
  try {
    await deprecateKnowledgeDocument(row.docId)
    notice.value = '已下架：版本 DEPRECATED，向量待异步清理'
    await loadDocs()
  } catch (e) {
    error.value = message(e, '下架失败')
  } finally {
    actingId.value = null
  }
}

function canRetry(row: KnowledgeDocumentRowDto): boolean {
  return ['FAILED', 'MANUAL_REVIEW', 'INDEXING'].includes(row.versionStatus)
}

/* ---------- Wiki 源 ---------- */
const sourceOpen = ref(false)
const sourceEditing = ref<WikiSourceDto | null>(null)
const sourceBusy = ref(false)
const sourceFormError = ref('')
const sourceForm = reactive({
  name: '',
  baseUrl: '',
  spaceKey: '',
  ksIds: '',
  credentialRef: '',
})

function openSourceCreate(): void {
  sourceEditing.value = null
  sourceForm.name = ''
  sourceForm.baseUrl = ''
  sourceForm.spaceKey = ''
  sourceForm.ksIds = sets.value[0] ? String(sets.value[0].ksId) : ''
  sourceForm.credentialRef = ''
  sourceFormError.value = ''
  sourceOpen.value = true
}

function openSourceEdit(row: WikiSourceDto): void {
  sourceEditing.value = row
  sourceForm.name = row.name
  sourceForm.baseUrl = row.baseUrl
  sourceForm.spaceKey = row.spaceKey
  sourceForm.ksIds = row.knowledgeSetIds.join(',')
  sourceForm.credentialRef = row.credentialRef == null ? '' : String(row.credentialRef)
  sourceFormError.value = ''
  sourceOpen.value = true
}

async function saveSource(): Promise<void> {
  sourceFormError.value = ''
  const credential = Number(sourceForm.credentialRef.trim())
  const common = {
    name: sourceForm.name.trim(),
    baseUrl: sourceForm.baseUrl.trim(),
    spaceKey: sourceForm.spaceKey.trim(),
    knowledgeSetIds: parseIds(sourceForm.ksIds),
  }
  if (!common.name || !common.baseUrl || !common.spaceKey) {
    sourceFormError.value = '名称 / 地址 / 空间标识均为必填'
    return
  }
  sourceBusy.value = true
  try {
    if (sourceEditing.value) {
      await updateWikiSource(sourceEditing.value.sourceId, {
        ...common,
        credentialRef: Number.isInteger(credential) ? credential : null,
        expectedRevision: sourceEditing.value.revision,
      })
      notice.value = 'Wiki 源已更新'
    } else {
      await createWikiSource({
        ...common,
        credentialRef: Number.isInteger(credential) && credential > 0 ? credential : null,
      })
      notice.value = 'Wiki 源已创建（保存前已做出站校验）'
    }
    sourceOpen.value = false
    await loadSources()
  } catch (e) {
    sourceFormError.value = message(e, '保存失败')
  } finally {
    sourceBusy.value = false
  }
}

async function toggleSource(row: WikiSourceDto): Promise<void> {
  try {
    const next = row.status === 'ACTIVE' ? 'DISABLED' : 'ACTIVE'
    await setWikiSourceStatus(row.sourceId, next, row.revision)
    notice.value = `同步源已${next === 'ACTIVE' ? '启用' : '停用'}`
    await loadSources()
  } catch (e) {
    sourceError.value = message(e, '启停失败')
  }
}

async function runSync(row: WikiSourceDto): Promise<void> {
  syncingId.value = row.sourceId
  try {
    const out = await syncWikiSource(row.sourceId)
    notice.value =
      `同步完成：新增 ${out.created} / 更新 ${out.updated} / 未变 ${out.unchanged} / ` +
      `下架 ${out.deprecated}（水位${out.advanced ? '已推进' : '未变'}）`
    await Promise.all([loadSources(), loadDocs()])
  } catch (e) {
    sourceError.value = message(e, '同步失败')
    await loadSources()
  } finally {
    syncingId.value = null
  }
}

function cursorText(row: WikiSourceDto): string {
  const at = row.cursorJson['last_updated_at']
  return typeof at === 'string' && at ? at.replace('T', ' ').slice(0, 19) : '—'
}

/* ---------- 案例入库 ---------- */
const caseOpen = ref(false)
const caseReviewId = ref('')
const caseKs = ref('')
const caseBusy = ref(false)
const caseError = ref('')
const caseResult = ref('')

function openCase(): void {
  caseReviewId.value = ''
  caseKs.value = sets.value[0] ? String(sets.value[0].ksId) : ''
  caseError.value = ''
  caseResult.value = ''
  caseOpen.value = true
}

async function doIngest(): Promise<void> {
  caseError.value = ''
  caseResult.value = ''
  const reviewId = Number(caseReviewId.value.trim())
  if (!Number.isInteger(reviewId) || reviewId <= 0) {
    caseError.value = '复核记录 ID 必须是正整数'
    return
  }
  caseBusy.value = true
  try {
    const out = await ingestReviewCase(reviewId, parseIds(caseKs.value))
    caseResult.value =
      `已入库：文档 #${out.docId} / 版本 #${out.docVersionId}（${out.status}）` +
      `\n外部键：${out.externalRef}`
    await loadDocs()
  } catch (e) {
    caseError.value = message(e, '案例入库失败')
  } finally {
    caseBusy.value = false
  }
}

/* ---------- 检索测试 / 附件下载 ---------- */
const searchQuery = ref('')
const searchTopK = ref('8')
const searchKsIds = ref<number[]>([])
const searchBusy = ref(false)
const searchError = ref('')
const searchResult = ref<KnowledgeSearchResultDto | null>(null)
const downloadingId = ref<number | null>(null)

function toggleSearchKs(id: number): void {
  const idx = searchKsIds.value.indexOf(id)
  if (idx >= 0) searchKsIds.value.splice(idx, 1)
  else searchKsIds.value.push(id)
}

async function runSearch(): Promise<void> {
  searchError.value = ''
  searchResult.value = null
  if (!searchQuery.value.trim()) {
    searchError.value = '请填写检索词'
    return
  }
  if (!searchKsIds.value.length) {
    searchError.value = '请至少选择一个知识集'
    return
  }
  const topK = Number(searchTopK.value)
  if (!Number.isInteger(topK) || topK <= 0 || topK > 50) {
    searchError.value = 'Top K 需为 1–50 的整数'
    return
  }
  searchBusy.value = true
  try {
    searchResult.value = await searchKnowledge({
      knowledgeSetIds: [...searchKsIds.value],
      query: searchQuery.value.trim(),
      topK,
    })
  } catch (e) {
    searchError.value = message(e, '检索失败')
  } finally {
    searchBusy.value = false
  }
}

async function downloadAttachment(docVersionId: number, title?: string): Promise<void> {
  downloadingId.value = docVersionId
  notice.value = ''
  try {
    await downloadKnowledgeAttachment(docVersionId, title ? `${title}` : undefined)
    notice.value = '原件已开始下载'
  } catch (e) {
    notice.value = message(e, '下载失败')
  } finally {
    downloadingId.value = null
  }
}
</script>

<template>
  <div class="knowledge">
    <!-- 知识库目录：一类资料一个库；上传归库，检索/授权按整库 -->
    <section class="card ks-libraries">
      <header class="card-head">
        <div>
          <h3 class="card-title">知识库目录</h3>
          <p class="hint">
            按资料类型建库（如「运维手册」「故障案例」「制度规范」），文档上传时归入对应知识库；
            检索测试与服务授权都以整个知识库为单位。
          </p>
        </div>
        <BaseButton type="primary" @click="openKsCreate">新建知识库</BaseButton>
      </header>
      <div class="ks-grid">
        <div
          class="ks-card"
          :class="{ on: activeKsId === null }"
          role="button"
          tabindex="0"
          @click="selectKs(null)"
          @keydown.enter="selectKs(null)"
        >
          <b>全部文档</b>
          <span class="ks-meta">不按知识库筛选</span>
        </div>
        <div
          v-for="s in sets"
          :key="s.ksId"
          class="ks-card"
          :class="{ on: activeKsId === Number(s.ksId) }"
          role="button"
          tabindex="0"
          @click="selectKs(Number(s.ksId))"
          @keydown.enter="selectKs(Number(s.ksId))"
        >
          <b>{{ s.name }}</b>
          <span class="ks-meta">
            {{ s.category || '未分类' }} ·
            {{ labelOf(KNOWLEDGE_GRADE_LABELS, s.grade || 'INTERNAL') }}
          </span>
          <span class="ks-count">{{ s.documentCount ?? s.memberCount ?? 0 }} 篇</span>
          <BaseButton class="ks-edit" @click.stop="openKsEdit(s)">编辑</BaseButton>
        </div>
      </div>
      <EmptyState v-if="!sets.length" text="还没有知识库：先新建一个，例如「运维手册」" />
    </section>

    <ListPageTemplate
      v-model:page="page"
      :title="pageTitle"
      :total="total"
      :page-size="pageSize"
      :loading="loading"
      @update:page="loadDocs"
    >
      <template #actions>
        <BaseButton type="primary" @click="openUpload">上传文档</BaseButton>
        <BaseButton @click="openCase">案例入库</BaseButton>
      </template>
      <template #filters>
        <label class="field-inline">
          <span class="label">版本状态</span>
          <select v-model="statusFilter">
            <option value="">全部</option>
            <option value="UPLOADED">已上传</option>
            <option value="PARSING">解析中</option>
            <option value="CHUNKING">分段中</option>
            <option value="INDEXING">索引中</option>
            <option value="PUBLISHED">已发布</option>
            <option value="FAILED">失败</option>
            <option value="MANUAL_REVIEW">待人工复核</option>
            <option value="DEPRECATED">已弃用</option>
          </select>
        </label>
        <BaseButton @click="page = 1; loadDocs()">查询</BaseButton>
        <span v-if="notice" class="notice">{{ notice }}</span>
      </template>

      <ErrorState v-if="error" :text="error" @retry="loadDocs" />
      <BaseTable v-else :columns="columns" :rows="docs" row-key="docVersionId" :loading="loading">
        <template #cell-ksIds="{ value }">
          <span>{{ ksNames(value as number[]) }}</span>
        </template>
        <template #cell-docStatus="{ value }">
          <StatusTag :tone="tone(String(value))" :text="labelOf(COMMON_STATUS_LABELS, value)" />
        </template>
        <template #cell-versionStatus="{ value }">
          <StatusTag :tone="tone(String(value))" :text="labelOf(DOC_STATUS_LABELS, value)" />
        </template>
        <template #cell-processStep="{ value }">
          <span class="mono">{{ value || '—' }}</span>
        </template>
        <template #cell-errorSummary="{ value }">
          <span class="err-cell" :title="String(value ?? '')">{{ value || '—' }}</span>
        </template>
        <template #cell-publishedAt="{ value }">
          <span class="mono">{{ fmt(value as string | null) }}</span>
        </template>
        <template #cell-actions="{ row }">
          <div class="row-actions">
            <BaseButton @click="openChunkConfig(row as KnowledgeDocumentRowDto)">分段</BaseButton>
            <BaseButton
              :loading="downloadingId === (row as KnowledgeDocumentRowDto).docVersionId"
              @click="downloadAttachment((row as KnowledgeDocumentRowDto).docVersionId, (row as KnowledgeDocumentRowDto).title)"
            >
              原件
            </BaseButton>
            <BaseButton
              v-if="canRetry(row as KnowledgeDocumentRowDto)"
              :loading="actingId === (row as KnowledgeDocumentRowDto).docVersionId"
              @click="reprocess(row as KnowledgeDocumentRowDto)"
            >
              重试
            </BaseButton>
            <BaseButton
              v-if="(row as KnowledgeDocumentRowDto).docStatus === 'ACTIVE'"
              :loading="actingId === (row as KnowledgeDocumentRowDto).docVersionId"
              @click="deprecate(row as KnowledgeDocumentRowDto)"
            >
              下架
            </BaseButton>
          </div>
        </template>
        <template #empty>
          <EmptyState text="暂无知识文档，先上传或配置 Wiki 同步源" />
        </template>
      </BaseTable>
    </ListPageTemplate>

    <!-- 检索测试 -->
    <section class="card">
      <header class="card-head">
        <div>
          <h3 class="card-title">检索测试</h3>
          <p class="hint">
            通道：精确匹配 / 关键词 / 向量（Milvus），RRF 融合后按父段恢复；结果只来自所选知识集的
            ACTIVE 成员版本，越权内容不会出现。向量通道不可用时在“降级”中标注。
          </p>
        </div>
        <BaseButton type="primary" :loading="searchBusy" @click="runSearch">检索</BaseButton>
      </header>
      <div class="search-bar">
        <BaseInput v-model="searchQuery" label="检索词" placeholder="例如：数据库连接数过高" />
        <BaseInput v-model="searchTopK" label="Top K" placeholder="8" />
      </div>
      <div class="ks-picker">
        <span class="ks-label">知识集</span>
        <label v-for="s in sets" :key="s.ksId" class="ks-chip">
          <input
            type="checkbox"
            :checked="searchKsIds.includes(s.ksId)"
            @change="toggleSearchKs(s.ksId)"
          />
          {{ s.name }}
        </label>
        <span v-if="!sets.length" class="hint">暂无可用知识集</span>
      </div>
      <p v-if="searchError" class="err" role="alert">{{ searchError }}</p>
      <template v-if="searchResult">
        <p class="hint">
          命中 {{ searchResult.total }} 条 · 引用 {{ searchResult.citations.length }} 条
          <span v-if="searchResult.degraded.length"> · 降级通道：{{ searchResult.degraded.join(', ') }}</span>
        </p>
        <div v-if="searchResult.citations.length" class="cite-list">
          <article v-for="(c, i) in searchResult.citations" :key="c.chunkId" class="cite">
            <div class="cite-head">
              <b>[{{ i + 1 }}] {{ c.docName }}</b>
              <span class="mono">v{{ c.version }} · {{ c.sectionPath || '—' }} · chunk #{{ c.chunkSeq }}</span>
              <BaseButton
                :loading="downloadingId === c.documentVersionId"
                @click="downloadAttachment(c.documentVersionId, c.docName)"
              >
                下载原文
              </BaseButton>
            </div>
            <p class="cite-body">{{ c.snippet }}</p>
          </article>
        </div>
        <EmptyState v-else text="没有命中内容（可换关键词或检查知识集成员）" />
        <details v-if="searchResult.items.length" class="raw-items">
          <summary>原始命中片段（{{ searchResult.items.length }}）</summary>
          <div v-for="it in searchResult.items" :key="it.chunkId" class="raw-item">
            <span class="mono">#{{ it.chunkId }} · RRF {{ it.rrfScore }} · {{ it.channels.join('/') }}</span>
            <p>{{ it.content }}</p>
          </div>
        </details>
      </template>
    </section>

    <!-- Wiki 同步源 -->
    <section class="card">
      <header class="card-head">
        <div>
          <h3 class="card-title">Wiki 同步源</h3>
          <p class="hint">
            把 Confluence/Wiki 空间里的页面增量同步到指定知识库：按 (更新时间, page_id) 断点续拉，
            同一页面只保留最新版本，内容未变不升版本；上游删除（trashed）的页面按 WIKI_DELETED 下架。
          </p>
        </div>
        <BaseButton type="primary" @click="openSourceCreate">新建同步源</BaseButton>
      </header>
      <ErrorState v-if="sourceError" :text="sourceError" @retry="loadSources" />
      <BaseTable v-else :columns="sourceColumns" :rows="sources" row-key="sourceId">
        <template #cell-status="{ value }">
          <StatusTag :tone="tone(String(value))" :text="labelOf(KNOWLEDGE_STATUS_LABELS, value)" />
        </template>
        <template #cell-cursor="{ row }">
          <span class="mono">{{ cursorText(row as WikiSourceDto) }}</span>
        </template>
        <template #cell-lastSyncAt="{ row }">
          <span class="mono">{{ fmt((row as WikiSourceDto).lastSyncAt) }}</span>
        </template>
        <template #cell-knowledgeSetIds="{ row }">
          <span>{{ ksNames((row as WikiSourceDto).knowledgeSetIds) }}</span>
        </template>
        <template #cell-lastError="{ value }">
          <span class="err-cell" :title="String(value ?? '')">{{ value || '—' }}</span>
        </template>
        <template #cell-actions="{ row }">
          <div class="row-actions">
            <BaseButton
              :loading="syncingId === (row as WikiSourceDto).sourceId"
              @click="runSync(row as WikiSourceDto)"
            >
              同步
            </BaseButton>
            <BaseButton @click="openSourceEdit(row as WikiSourceDto)">编辑</BaseButton>
            <BaseButton @click="toggleSource(row as WikiSourceDto)">
              {{ (row as WikiSourceDto).status === 'ACTIVE' ? '停用' : '启用' }}
            </BaseButton>
          </div>
        </template>
        <template #empty>
          <EmptyState text="尚未配置 Wiki 同步源" />
        </template>
      </BaseTable>
    </section>

    <!-- 新建 / 编辑知识库 -->
    <BaseDrawer
      v-model:open="ksOpen"
      :title="ksEditing ? `编辑知识库 · ${ksEditing.name}` : '新建知识库'"
      :width="460"
    >
      <div class="form">
        <BaseInput v-model="ksForm.name" label="知识库名称" placeholder="如：运维手册" />
        <BaseInput
          v-model="ksForm.category"
          label="分类（可选）"
          placeholder="如：运维手册 / 故障案例 / 制度规范"
        />
        <label class="field-inline">
          <span class="label">分级</span>
          <select v-model="ksForm.grade">
            <option v-for="g in KNOWLEDGE_GRADE_OPTIONS" :key="g.value" :value="g.value">
              {{ g.label }}
            </option>
          </select>
        </label>
        <p class="hint">
          分级只用于标注与筛选；谁能在检索/问答时使用哪个知识库，到「服务授权」按整库勾选。
          新建后创建者会自动获得该库的数据授权。
        </p>
        <p v-if="ksError" class="err" role="alert">{{ ksError }}</p>
      </div>
      <template #footer>
        <BaseButton @click="ksOpen = false">取消</BaseButton>
        <BaseButton type="primary" :loading="ksSaving" @click="saveKs">保存</BaseButton>
      </template>
    </BaseDrawer>

    <!-- 上传（三步向导：分段模式 → 文件 → 确认） -->
    <BaseDrawer v-model:open="uploadOpen" title="上传知识文档" :width="620">
      <div class="form">
        <ol class="wizard-steps">
          <li :class="{ on: uploadStep === 1, done: uploadStep > 1 }"><b>1</b>分段模式</li>
          <li :class="{ on: uploadStep === 2, done: uploadStep > 2 }"><b>2</b>选择文件</li>
          <li :class="{ on: uploadStep === 3 }"><b>3</b>确认上传</li>
        </ol>

        <template v-if="uploadStep === 1">
          <p class="hint">先确定这段知识怎么切分。分段方式会随文档版本保存，后续重切沿用同一配置。</p>
          <div class="mode-cards">
            <button
              v-for="m in chunkOptions?.modes ?? [
                { value: 'PARENT_CHILD', label: '父子分段', description: '父段保留章节全文，子段用于检索，命中后回填上下文' },
                { value: 'GENERAL', label: '通用分段', description: '按分隔符切成等长片段，结构简单，适合短文档' },
              ]"
              :key="m.value"
              type="button"
              class="mode-card"
              :class="{ on: chunkForm.mode === m.value }"
              @click="chunkForm.mode = m.value as ChunkConfigDto['mode']"
            >
              <strong>{{ m.label }}</strong>
              <span>{{ m.description }}</span>
            </button>
          </div>

          <label class="field-inline">
            <span class="label">分段符</span>
            <select v-model="chunkForm.separatorPreset" @change="onSeparatorChange">
              <option
                v-for="p in chunkOptions?.separatorPresets ?? [
                  { value: 'PARAGRAPH', label: '按段落（空行）', separator: '\n\n' },
                  { value: 'LINE', label: '按换行', separator: '\n' },
                  { value: 'SENTENCE', label: '按句号', separator: '。' },
                  { value: 'CUSTOM', label: '自定义', separator: '' },
                ]"
                :key="p.value"
                :value="p.value"
              >
                {{ p.label }}
              </option>
            </select>
          </label>
          <div v-if="chunkForm.separatorPreset === 'CUSTOM'" class="field-inline">
            <span class="label">自定义分段符（最多 8 个字符）</span>
            <input
              v-model="customSeparator"
              maxlength="8"
              class="text-input"
              placeholder="例如：；"
              @input="onCustomSeparator"
            />
          </div>

          <div class="grid-2">
            <label class="field-inline">
              <span class="label">每段最大字数</span>
              <input v-model.number="chunkForm.chunkSize" type="number" min="32" max="4096" class="text-input" />
            </label>
            <label class="field-inline">
              <span class="label">相邻段重叠字数</span>
              <input v-model.number="chunkForm.overlap" type="number" min="0" :max="Math.floor(chunkForm.chunkSize / 2)" class="text-input" />
            </label>
          </div>
          <p class="hint">{{ chunkSummary }}</p>
        </template>

        <template v-else-if="uploadStep === 2">
          <label class="field-inline">
            <span class="label">文件（md / pdf / docx / xlsx / html）</span>
            <input type="file" accept=".md,.pdf,.docx,.xlsx,.html,.htm" @change="pickFile" />
          </label>
          <BaseInput v-model="uploadTitle" label="标题（可选，默认取文件名）" />
          <div class="field-inline">
            <span class="label">归入知识库（可多选，留空表示稍后再归库）</span>
            <div v-if="sets.length" class="ks-picks">
              <label v-for="s in sets" :key="s.ksId" class="ks-pick">
                <input
                  type="checkbox"
                  :checked="parseIds(uploadKs).includes(Number(s.ksId))"
                  @change="toggleUploadKs(Number(s.ksId))"
                />
                <span>{{ s.name }}</span>
              </label>
            </div>
            <p v-else class="hint">暂无知识库，可先在顶部「新建知识库」，或直接上传后再归库。</p>
          </div>
          <p class="hint">原件入 MinIO 原件桶，随后排队解析 → 分段 → 向量化 → 发布。</p>
        </template>

        <template v-else>
          <dl class="confirm">
            <dt>文件</dt><dd>{{ uploadFile?.name ?? '—' }}</dd>
            <dt>标题</dt><dd>{{ uploadTitle.trim() || uploadFile?.name?.replace(/\.[^.]+$/, '') || '—' }}</dd>
            <dt>知识库</dt><dd>{{ parseIds(uploadKs).length ? parseIds(uploadKs).map(ksName).join('、') : '不归库（稍后加入）' }}</dd>
            <dt>分段模式</dt><dd>{{ modeLabel }}</dd>
            <dt>分段符</dt><dd>{{ separatorLabel }}<span v-if="chunkForm.separatorPreset === 'CUSTOM'" class="mono">（{{ chunkForm.separator }}）</span></dd>
            <dt>每段上限</dt><dd>{{ chunkForm.chunkSize }} 字<span v-if="chunkForm.overlap">，重叠 {{ chunkForm.overlap }} 字</span></dd>
          </dl>
          <p class="hint">上传后进入解析/索引队列；成功后可在文档列表点“分段”查看实际父/子段数量。</p>
        </template>

        <p v-if="uploadError" class="err" role="alert">{{ uploadError }}</p>
      </div>
      <template #footer>
        <BaseButton @click="uploadOpen = false">取消</BaseButton>
        <BaseButton v-if="uploadStep > 1" @click="prevUploadStep">上一步</BaseButton>
        <BaseButton v-if="uploadStep < 3" type="primary" @click="nextUploadStep">下一步</BaseButton>
        <BaseButton v-else type="primary" :loading="uploadBusy" @click="doUpload">上传并处理</BaseButton>
      </template>
    </BaseDrawer>

    <!-- 分段配置查看 / 重切 -->
    <BaseDrawer v-model:open="chunkOpen" title="分段配置" :width="620">
      <div class="form">
        <p v-if="chunkBusy && !chunkDetail" class="hint">读取中…</p>
        <template v-if="chunkDetail">
          <dl class="confirm">
            <dt>文档</dt><dd>{{ chunkTarget?.title ?? '—' }}</dd>
            <dt>版本状态</dt><dd>{{ labelOf(DOC_STATUS_LABELS, chunkDetail.status) }}</dd>
            <dt>已落库</dt><dd>{{ chunkDetail.chunkTotal }} 段（父段 {{ chunkDetail.parentChunks }} / 子段 {{ chunkDetail.childChunks }}）</dd>
          </dl>
          <p v-if="!chunkEditable" class="hint">
            当前状态不可修改分段配置；仅失败、待人工复核或索引过期时可重切。已发布文档请上传新版本。
          </p>
          <template v-else>
            <div class="mode-cards">
              <button
                v-for="m in chunkOptions?.modes ?? []"
                :key="m.value"
                type="button"
                class="mode-card"
                :class="{ on: chunkForm.mode === m.value }"
                @click="chunkForm.mode = m.value as ChunkConfigDto['mode']"
              >
                <strong>{{ m.label }}</strong>
                <span>{{ m.description }}</span>
              </button>
            </div>
            <label class="field-inline">
              <span class="label">分段符</span>
              <select v-model="chunkForm.separatorPreset" @change="onSeparatorChange">
                <option v-for="p in chunkOptions?.separatorPresets ?? []" :key="p.value" :value="p.value">
                  {{ p.label }}
                </option>
              </select>
            </label>
            <div v-if="chunkForm.separatorPreset === 'CUSTOM'" class="field-inline">
              <span class="label">自定义分段符（最多 8 个字符）</span>
              <input v-model="customSeparator" maxlength="8" class="text-input" @input="onCustomSeparator" />
            </div>
            <div class="grid-2">
              <label class="field-inline">
                <span class="label">每段最大字数</span>
                <input v-model.number="chunkForm.chunkSize" type="number" min="32" max="4096" class="text-input" />
              </label>
              <label class="field-inline">
                <span class="label">相邻段重叠字数</span>
                <input v-model.number="chunkForm.overlap" type="number" min="0" :max="Math.floor(chunkForm.chunkSize / 2)" class="text-input" />
              </label>
            </div>
            <p class="hint">保存后会清空当前分段并重新排队切分/索引，检索结果以新切分为准。</p>
          </template>
        </template>
        <p v-if="chunkError" class="err" role="alert">{{ chunkError }}</p>
      </div>
      <template #footer>
        <BaseButton @click="chunkOpen = false">关闭</BaseButton>
        <BaseButton v-if="chunkEditable" type="primary" :loading="chunkBusy" @click="saveChunkConfig">保存并重切</BaseButton>
      </template>
    </BaseDrawer>

    <!-- 新建 / 编辑同步源 -->
    <BaseDrawer
      v-model:open="sourceOpen"
      :title="sourceEditing ? `编辑同步源 · ${sourceEditing.name}` : '新建 Wiki 同步源'"
      :width="620"
    >
      <div class="form">
        <BaseInput v-model="sourceForm.name" label="名称" placeholder="运维知识库" />
        <BaseInput
          v-model="sourceForm.baseUrl"
          label="Base URL"
          placeholder="https://wiki.example.com"
        />
        <BaseInput v-model="sourceForm.spaceKey" label="空间标识 spaceKey" placeholder="OPS" />
        <BaseInput v-model="sourceForm.ksIds" label="目标知识集 ID（逗号分隔）" placeholder="1,2" />
        <BaseInput
          v-model="sourceForm.credentialRef"
          label="凭据 ID（可选，Bearer 注入）"
          placeholder="留空表示匿名访问"
        />
        <p class="hint">
          保存与每次同步都会经 EgressGuard 校验：回环/私网默认拒绝，需在
          OPS_EGRESS_PRIVATE_ALLOW 的 WIKI 项显式放行网段。
        </p>
        <p v-if="sourceFormError" class="err" role="alert">{{ sourceFormError }}</p>
      </div>
      <template #footer>
        <BaseButton @click="sourceOpen = false">取消</BaseButton>
        <BaseButton type="primary" :loading="sourceBusy" @click="saveSource">保存</BaseButton>
      </template>
    </BaseDrawer>

    <!-- 案例入库 -->
    <BaseDrawer v-model:open="caseOpen" title="已复核案例入库" :width="560">
      <div class="form">
        <BaseInput v-model="caseReviewId" label="复核记录 review_id" placeholder="123" />
        <BaseInput v-model="caseKs" label="目标知识集 ID（逗号分隔）" placeholder="1" />
        <p class="hint">
          写入 doc_type=CASE / source=CASE_REVIEW，外部键 review:{id}：同一复核重复提交不升版本。
        </p>
        <pre v-if="caseResult" class="result">{{ caseResult }}</pre>
        <p v-if="caseError" class="err" role="alert">{{ caseError }}</p>
      </div>
      <template #footer>
        <BaseButton @click="caseOpen = false">关闭</BaseButton>
        <BaseButton type="primary" :loading="caseBusy" @click="doIngest">入库</BaseButton>
      </template>
    </BaseDrawer>
  </div>
</template>

<style scoped>
.knowledge {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.card {
  border: 1px solid var(--line, #e5e7eb);
  border-radius: 10px;
  padding: 16px;
  background: var(--panel, #fff);
}
.card-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 8px;
}
.card-title {
  margin: 0 0 4px;
  font-size: 15px;
}
.hint {
  color: var(--muted, #6b7280);
  font-size: 12px;
  margin: 0;
  max-width: 880px;
}
.form {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.row-actions {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}
.err-cell {
  display: inline-block;
  max-width: 210px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  vertical-align: bottom;
}
.err {
  color: var(--danger, #b91c1c);
  font-size: 12px;
}
.notice {
  color: var(--ok, #047857);
  font-size: 12px;
}
.result {
  background: #f9fafb;
  border-radius: 6px;
  padding: 10px;
  font-size: 12px;
  white-space: pre-wrap;
}
.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 12px;
}
.search-bar {
  display: grid;
  grid-template-columns: minmax(280px, 1fr) 110px;
  gap: 12px;
  margin-bottom: 10px;
}
.ks-picker {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 14px;
  margin-bottom: 10px;
}
.ks-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}
.ks-card {
  position: relative;
  min-width: 210px;
  max-width: 280px;
  padding: 12px 14px;
  border: 1px solid var(--line, #e5e7eb);
  border-radius: 8px;
  background: var(--panel, #fff);
  display: flex;
  flex-direction: column;
  gap: 4px;
  cursor: pointer;
  text-align: left;
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}
.ks-card:hover {
  border-color: var(--acc, #6366f1);
}
.ks-card.on {
  border-color: var(--acc, #6366f1);
  box-shadow: inset 0 0 0 1px var(--acc, #6366f1);
}
.ks-card b {
  font-size: 13px;
  padding-right: 44px;
}
.ks-meta {
  font-size: 12px;
  color: var(--muted, #6b7280);
}
.ks-count {
  font-size: 12px;
  color: var(--txt-2, #4b5563);
}
.ks-edit {
  position: absolute;
  top: 8px;
  right: 8px;
}
.ks-label {
  font-size: 12px;
  color: var(--muted, #6b7280);
}
.ks-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  padding: 3px 8px;
  border: 1px solid var(--line, #e5e7eb);
  border-radius: 999px;
}
.cite-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 10px;
}
.cite {
  border: 1px solid var(--line, #e5e7eb);
  border-radius: 8px;
  padding: 10px 12px;
}
.cite-head {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.cite-head b {
  font-size: 13px;
}
.cite-body {
  margin: 6px 0 0;
  font-size: 12.5px;
  line-height: 1.7;
  color: var(--text, #111827);
  white-space: pre-wrap;
}
.raw-items {
  margin-top: 10px;
  font-size: 12px;
  color: var(--muted, #6b7280);
}
.raw-item {
  border-top: 1px dashed var(--line, #e5e7eb);
  padding: 6px 0;
}
.raw-item p {
  margin: 4px 0 0;
  color: var(--text, #111827);
  white-space: pre-wrap;
}

/* 上传向导 / 分段配置 */
.wizard-steps {
  display: flex;
  gap: 8px;
  margin: 0 0 14px;
  padding: 0;
  list-style: none;
}
.wizard-steps li {
  flex: 1;
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 7px 10px;
  border: 1px solid var(--line, #e5e7eb);
  border-radius: 8px;
  color: var(--txt-3, #6b7280);
  font-size: 12px;
}
.wizard-steps li b {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 18px;
  height: 18px;
  border-radius: 50%;
  background: var(--panel-2, #f3f4f6);
  font-size: 11px;
}
.wizard-steps li.on {
  border-color: var(--acc, #2563eb);
  color: var(--txt, #111827);
}
.wizard-steps li.on b {
  background: var(--acc, #2563eb);
  color: #fff;
}
.wizard-steps li.done {
  color: var(--txt, #111827);
}
.mode-cards {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
  margin: 10px 0 14px;
}
.mode-card {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 12px;
  text-align: left;
  border: 1px solid var(--line, #e5e7eb);
  border-radius: 10px;
  background: var(--panel, #fff);
  cursor: pointer;
  font-size: 12px;
  color: var(--txt-2, #4b5563);
}
.mode-card strong {
  font-size: 13px;
  color: var(--txt, #111827);
}
.mode-card.on {
  border-color: var(--acc, #2563eb);
  box-shadow: 0 0 0 2px color-mix(in srgb, var(--acc, #2563eb) 18%, transparent);
}
.grid-2 {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
}
.ks-picks {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 14px;
  padding: 8px 10px;
  border: 1px solid var(--line, #e5e7eb);
  border-radius: 8px;
  max-height: 160px;
  overflow: auto;
}
.ks-pick {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  white-space: nowrap;
}
.text-input {
  height: 32px;
  padding: 0 10px;
  border: 1px solid var(--line, #e5e7eb);
  border-radius: 8px;
  background: var(--panel, #fff);
  color: var(--txt, #111827);
  font-size: 12.5px;
}
.confirm {
  display: grid;
  grid-template-columns: 88px minmax(0, 1fr);
  gap: 10px;
  margin: 0 0 12px;
  padding: 12px;
  border: 1px solid var(--line, #e5e7eb);
  border-radius: 10px;
  background: var(--panel-2, #f9fafb);
  font-size: 12.5px;
}
.confirm dt {
  color: var(--txt-3, #6b7280);
}
.confirm dd {
  margin: 0;
  color: var(--txt, #111827);
  overflow-wrap: anywhere;
}
</style>
