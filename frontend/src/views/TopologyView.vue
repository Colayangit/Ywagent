<script setup lang="ts">
/* M3-03 图谱构建工作台 + M4-21 关系接入：
 * - 关系接入（推荐）：选库表/接口 → 选字段 → 预览 → 构建发布，不用写 YAML；
 * - YAML 五 Tab（高级）：数据预览/节点对象/关系预览/构建记录/拓扑浏览。
 * 后端：core/api/v1/topology.py + core/modules/topology/{service,relation_sources}.py */
import { computed, onMounted, ref, watch } from 'vue'
import { useToastStore } from '@/stores/toast'
import ListPageTemplate from '@/views/templates/ListPageTemplate.vue'
import BaseTable, { type TableColumn } from '@/components/ui/BaseTable.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import MoreActions from '@/components/ui/MoreActions.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import StatusTag from '@/components/ui/StatusTag.vue'
import EmptyState from '@/components/ui/EmptyState.vue'
import ErrorState from '@/components/ui/ErrorState.vue'
import { GRAPH_STATUS_LABELS, labelOf } from '@/utils/labels'
import {
  abortGraphBuild,
  buildRelationSource,
  deleteRelationSource,
  fetchDatasources,
  fetchGraphBuilds,
  fetchGraphView,
  fetchGraphWebhooks,
  createGraphWebhook,
  deleteGraphWebhook,
  fetchGraphWebhookLastPayload,
  suggestWebhookMappingAi,
  updateGraphWebhookMapping,
  fetchRelationSources,
  importTopology,
  previewRelationSource,
  previewTopology,
  publishGraphBuild,
} from '@/api/endpoints'
import type {
  DatasourceDto,
  GraphBuildDto,
  GraphRelationPreviewDto,
  GraphRelationSourceDto,
  GraphViewDto,
  TopologyPreviewDto,
} from '@/api/types'
import { RELATION_SOURCE_STATUS_LABELS } from '@/utils/labels'
import RelationSourceWizard from '@/components/topology/RelationSourceWizard.vue'
import GraphEchart from '@/components/topology/GraphEchart.vue'

type TabKey = 'sources' | 'preview' | 'match' | 'relations' | 'builds' | 'graph'

import { useActionConfirm } from '@/composables/useActionConfirm'

const ask = useActionConfirm()

function message(e: unknown, fallback: string): string {
  const anyE = e as { body?: { message?: string; details?: { reason?: string } }; message?: string }
  const reason = anyE?.body?.details?.reason
  const base = anyE?.body?.message || anyE?.message || fallback
  return reason ? `${base}（${reason}）` : base
}

const toast = useToastStore()

const TABS: Array<{ key: TabKey; label: string; advanced?: boolean }> = [
  { key: 'sources', label: '关系接入' },
  { key: 'preview', label: 'YAML 导入', advanced: true },
  { key: 'match', label: '节点对象', advanced: true },
  { key: 'relations', label: '关系预览', advanced: true },
  { key: 'builds', label: '构建记录' },
  { key: 'graph', label: '拓扑浏览' },
]
/** 默认只露出「关系接入 / 构建记录 / 拓扑浏览」三步；YAML 相关 Tab 收进高级模式。 */
const showAdvanced = ref(false)
const visibleTabs = computed(() => TABS.filter((t) => showAdvanced.value || !t.advanced))
watch(showAdvanced, (on) => {
  if (!on && ['preview', 'match', 'relations'].includes(activeTab.value)) {
    activeTab.value = 'sources'
  }
})

const STEPS = [
  '创建 BUILDING 构建记录',
  'Neo4j 写入带 build_id 的待发布批次',
  '校验节点/边数量与关系完整性',
  '事务内切换活动版本指针',
  '新查询统一携带活动 build_id',
  '失败/中止：清理批次并登记孤立批次',
  '旧版本按引用检查与保留期清理',
]

const activeTab = ref<TabKey>('sources')
const error = ref('')

/* ---------- 推送接入（webhook） ---------- */
const hookOpen = ref(false)
const hookList = ref<Array<{ webhookSourceId: number; name: string; code: string; publish: boolean; status: string; mappingReady: boolean; hasSample: boolean }>>([])
const hookCreating = ref(false)
const hookForm = ref({ name: '', code: '', path: '', fromField: '', toField: '', typeField: '', type: 'DEPENDS_ON', assetType: 'Service', publish: false })
const hookCreated = ref<{ token: string; url: string } | null>(null)

const hookSample = ref('')
const hookParsed = ref<{ fields: string[]; rows: number; path: string } | null>(null)
const hookAiLoading = ref(false)

function parseSampleJson(): void {
  let doc: unknown
  try {
    doc = JSON.parse(hookSample.value)
  } catch {
    toast.error('样例不是合法 JSON，请检查内容')
    return
  }
  const isRowList = (v: unknown) =>
    Array.isArray(v) && v.length > 0 && v.every(x => typeof x === 'object' && x !== null)
  let found: { rows: Record<string, unknown>[]; path: string } | null = null
  if (isRowList(doc)) {
    found = { rows: doc as Record<string, unknown>[], path: '' }
  } else {
    const queue: Array<{ v: unknown; path: string }> = [{ v: doc, path: '' }]
    while (queue.length && !found) {
      const cur = queue.shift()!
      if (cur.v && typeof cur.v === 'object' && !Array.isArray(cur.v)) {
        for (const [k, val] of Object.entries(cur.v as Record<string, unknown>)) {
          if (isRowList(val)) { found = { rows: val as Record<string, unknown>[], path: cur.path ? `${cur.path}.${k}` : k }; break }
          queue.push({ v: val, path: cur.path ? `${cur.path}.${k}` : k })
        }
      } else if (Array.isArray(cur.v)) {
        queue.push(...cur.v.slice(0, 20).map(x => ({ v: x, path: cur.path })))
      }
    }
  }
  if (!found) {
    toast.error('未能在样例中找到"对象数组"（形如 [{...},{...}]）——请调整样例或手动填写数据路径')
    return
  }
  const fields = Array.from(new Set(found.rows.flatMap(r => Object.keys(r))))
  hookParsed.value = { fields, rows: found.rows.length, path: found.path }
  hookForm.value.path = found.path
  if (!fields.includes(hookForm.value.fromField)) hookForm.value.fromField = fields[0] ?? ''
  if (!fields.includes(hookForm.value.toField)) hookForm.value.toField = fields[1] ?? fields[0] ?? ''
  if (fields.includes('type')) hookForm.value.typeField = 'type'
  toast.success(`解析成功：识别到 ${found.rows.length} 行数据、${fields.length} 个字段`)
}

async function aiMapping(): Promise<void> {
  if (!hookSample.value.trim()) {
    toast.error('请先粘贴或上传上游数据样例')
    return
  }
  hookAiLoading.value = true
  try {
    let sample: unknown = hookSample.value
    try { sample = JSON.parse(hookSample.value) } catch { /* 保留文本交给后端判 */ }
    const r = await suggestWebhookMappingAi(sample)
    const s = r.data
    hookParsed.value = { fields: s.fields ?? [], rows: s.rows ?? 0, path: s.path ?? '' }
    hookForm.value.path = s.path ?? ''
    hookForm.value.fromField = s.from_field ?? ''
    hookForm.value.toField = s.to_field ?? ''
    hookForm.value.typeField = s.type_field ?? ''
    hookForm.value.type = s.type || 'DEPENDS_ON'
    hookForm.value.assetType = s.asset_type || 'Service'
    toast.success(`AI 已识别映射（置信度 ${s.confidence ?? 'low'}）${s.notes ? '：' + s.notes : ''}——请核对后创建/保存`)
  } catch (e) {
    toast.error(`AI 识别失败：${message(e, '请改用下拉框手动选择字段')}`)
  } finally {
    hookAiLoading.value = false
  }
}

function readHookFile(ev: Event): void {
  const file = (ev.target as HTMLInputElement).files?.[0]
  if (!file) return
  const reader = new FileReader()
  reader.onload = () => { hookSample.value = String(reader.result ?? '') }
  reader.readAsText(file)
}

async function loadHooks(): Promise<void> {
  try {
    const r = await fetchGraphWebhooks()
    hookList.value = ((r.data ?? []) as unknown as Array<Record<string, unknown>>).map(x => ({
      webhookSourceId: Number(x.webhookSourceId),
      name: String(x.name ?? ''),
      code: String(x.code ?? ''),
      publish: Boolean(x.publish),
      status: String(x.status ?? ''),
      mappingReady: Boolean((x.mapping as Record<string, unknown> | undefined)?.from_field),
      hasSample: Boolean(x.lastPayload || x.last_payload),
    }))
  } catch (e) {
    toast.error(`推送配置加载失败：${message(e, '操作失败')}`)
  }
}

async function createHook(): Promise<void> {
  if (!hookForm.value.name || !hookForm.value.code) {
    toast.error('配置名称和标识为必填')
    return
  }
  const mapping: Record<string, unknown> = hookParsed.value
    ? {
        path: hookForm.value.path || undefined,
        from_field: hookForm.value.fromField,
        to_field: hookForm.value.toField,
        type_field: hookForm.value.typeField || undefined,
        type: hookForm.value.type,
        asset_type: hookForm.value.assetType,
      }
    : {}
  hookCreating.value = true
  try {
    const r = await createGraphWebhook({
      name: hookForm.value.name,
      code: hookForm.value.code,
      publish: hookForm.value.publish,
      mapping,
    })
    hookCreated.value = {
      token: r.data.token,
      url: `${location.origin}/api/v1/ingest/graph/${r.data.code}`,
    }
    await loadHooks()
  } catch (e) {
    toast.error(`创建失败：${message(e, '操作失败')}`)
  } finally {
    hookCreating.value = false
  }
}

const hookEditingId = ref<number | null>(null)
const hookEditingName = ref('')

async function loadLastPayload(id: number): Promise<void> {
  try {
    const r = await fetchGraphWebhookLastPayload(id)
    const payload = r.data
    if (!payload) {
      toast.error('还没有收到过推送——等上游推送一次后再配置映射')
      return
    }
    hookSample.value = JSON.stringify(payload, null, 2)
    hookEditingId.value = id
    hookEditingName.value = hookList.value.find(x => x.webhookSourceId === id)?.name ?? ''
    parseSampleJson()
  } catch (e) {
    toast.error(`读取最近推送失败：${message(e, '操作失败')}`)
  }
}

async function saveMapping(): Promise<void> {
  if (!hookEditingId.value || !hookParsed.value) return
  if (!hookForm.value.fromField || !hookForm.value.toField) {
    toast.error('请选择起点和终点字段')
    return
  }
  try {
    await updateGraphWebhookMapping(hookEditingId.value, {
      path: hookForm.value.path || undefined,
      from_field: hookForm.value.fromField,
      to_field: hookForm.value.toField,
      type_field: hookForm.value.typeField || undefined,
      type: hookForm.value.type,
      asset_type: hookForm.value.assetType,
    })
    toast.success('映射已保存，之后推送将自动构建发布')
    hookEditingId.value = null
    await loadHooks()
  } catch (e) {
    toast.error(`保存失败：${message(e, '操作失败')}`)
  }
}

async function removeHook(id: number): Promise<void> {
  if (!(await ask(`删除该推送配置？删除后其令牌立即失效。`, '', '删除推送配置', true))) return
  try {
    await deleteGraphWebhook(id)
    toast.success('已删除')
    await loadHooks()
  } catch (e) {
    toast.error(`删除失败：${message(e, '操作失败')}`)
  }
}

function openHookDrawer(): void {
  hookOpen.value = true
  void loadHooks()
}


const YAML_TMPL = `assets:
  - asset_type: BusinessSystem
    name: 订单系统
    source_type: cmdb
    external_key: biz-order
    environment: production
  - asset_type: Service
    name: order-api
    source_type: cmdb
    external_key: svc-order-api
    environment: production
  - asset_type: DatabaseInstance
    name: order-db
    source_type: cmdb
    external_key: db-order-01
    environment: production
relations:
  - type: CONTAINS
    from: biz-order
    to: svc-order-api
    environment: production
  - type: DEPENDS_ON
    from: svc-order-api
    to: db-order-01
    environment: production
`

const yamlText = ref(YAML_TMPL)
const previewing = ref(false)
const building = ref(false)
const preview = ref<TopologyPreviewDto | null>(null)
const previewError = ref('')

function msg(e: unknown, fallback: string): string {
  return e instanceof Error ? e.message : fallback
}

async function runPreview(): Promise<void> {
  previewing.value = true
  previewError.value = ''
  try {
    preview.value = await previewTopology(yamlText.value)
    activeTab.value = 'match'
    toast.success(`预览完成：对象 ${preview.value.summary.assetCount}、关系 ${preview.value.summary.relationCount}`)
  } catch (e) {
    previewError.value = msg(e, '预览失败')
  } finally {
    previewing.value = false
  }
}

async function runBuild(): Promise<void> {
  building.value = true
  previewError.value = ''
  try {
    const built = await importTopology(yamlText.value, false)
    toast.success(`构建 ${built.bizNo ?? built.buildId} 已完成：${built.status}（${built.nodeCount} 节点 / ${built.edgeCount} 边）`)
    await loadBuilds()
    activeTab.value = 'builds'
  } catch (e) {
    previewError.value = msg(e, '构建失败')
  } finally {
    building.value = false
  }
}

/* ---------- 构建记录 ---------- */
const builds = ref<GraphBuildDto[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 10
const loading = ref(false)
const statusFilter = ref('')
const actingId = ref<number | null>(null)
const selected = ref<GraphBuildDto | null>(null)

async function loadBuilds(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    const res = await fetchGraphBuilds(page.value, pageSize, statusFilter.value || undefined)
    builds.value = res.items
    total.value = res.total
    if (!selected.value && res.items.length) selected.value = res.items[0]
  } catch (e) {
    error.value = msg(e, '构建记录加载失败')
  } finally {
    loading.value = false
  }
}
/* ---------- M4-21 关系接入 ---------- */
const datasources = ref<DatasourceDto[]>([])
const sources = ref<GraphRelationSourceDto[]>([])
const sourcesLoading = ref(false)
const sourcesError = ref('')
const wizardOpen = ref(false)
const wizardEditing = ref<GraphRelationSourceDto | null>(null)
const savedPreview = ref<GraphRelationPreviewDto | null>(null)
const previewTarget = ref<GraphRelationSourceDto | null>(null)
const sourceBusy = ref<number | null>(null)

async function loadDatasources(): Promise<void> {
  try {
    const res = await fetchDatasources(1, 200)
    datasources.value = res.items
  } catch {
    datasources.value = []
  }
}

async function loadSources(): Promise<void> {
  sourcesLoading.value = true
  sourcesError.value = ''
  try {
    sources.value = await fetchRelationSources()
  } catch (e) {
    sourcesError.value = msg(e, '关系接入列表加载失败')
  } finally {
    sourcesLoading.value = false
  }
}

function datasourceName(id: number): string {
  return datasources.value.find((d) => d.datasourceId === id)?.name ?? `#${id}`
}

function mapText(row: GraphRelationSourceDto, key: string): string {
  const value = (row.mappingJson || {})[key]
  return value === null || value === undefined || value === '' ? '—' : String(value)
}

function openSourceCreate(): void {
  wizardEditing.value = null
  wizardOpen.value = true
}

function openSourceEdit(row: GraphRelationSourceDto): void {
  wizardEditing.value = row
  wizardOpen.value = true
}

async function onSourceDone(name: string): Promise<void> {
  toast.success(`关系接入「${name}」已构建`)
  activeTab.value = 'builds'
  await Promise.all([loadSources(), loadBuilds()])
}

async function previewSaved(row: GraphRelationSourceDto): Promise<void> {
  sourceBusy.value = row.relationSourceId
  sourcesError.value = ''
  try {
    savedPreview.value = await previewRelationSource(row.relationSourceId)
    previewTarget.value = row
  } catch (e) {
    sourcesError.value = msg(e, '预览失败，请检查数据源与字段映射')
  } finally {
    sourceBusy.value = null
  }
}

async function buildSaved(row: GraphRelationSourceDto): Promise<void> {
  if (!(await ask(`按「${row.name}」构建并发布为活动图谱？`, '旧版本会保留，可回切。', '构建并发布'))) return
  sourceBusy.value = row.relationSourceId
  sourcesError.value = ''
  try {
    const built = await buildRelationSource(row.relationSourceId, true)
    toast.success(`构建 ${built.bizNo ?? built.buildId} 已发布：${built.nodeCount} 节点 / ${built.edgeCount} 边`)
    await loadBuilds()
    activeTab.value = 'builds'
  } catch (e) {
    // 透出后端 issues 细节（如「没有生成任何关系」），不只给笼统提示
    const detail = (e as { details?: { issues?: unknown[] } })?.details?.issues
    const suffix = Array.isArray(detail) && detail.length
      ? `：${detail.slice(0, 3).map((i) => String((i as { message?: string })?.message ?? '')).join('；')}`
      : ''
    sourcesError.value = msg(e, '构建失败，请先预览确认关系') + suffix
  } finally {
    sourceBusy.value = null
  }
}

async function removeSource(row: GraphRelationSourceDto): Promise<void> {
  if (!(await ask(`删除关系接入「${row.name}」？`, '只删配置，已发布的图谱不受影响。', '删除配置', true))) return
  sourceBusy.value = row.relationSourceId
  try {
    await deleteRelationSource(row.relationSourceId)
    if (savedPreview.value?.relationSourceId === row.relationSourceId) {
      savedPreview.value = null
    }
    await loadSources()
    toast.success('关系接入已删除')
  } catch (e) {
    sourcesError.value = msg(e, '删除失败')
  } finally {
    sourceBusy.value = null
  }
}

onMounted(() => {
  void loadBuilds()
  void loadDatasources()
  void loadSources()
})

async function publish(row: GraphBuildDto): Promise<void> {
  actingId.value = row.buildId
  try {
    await publishGraphBuild(row.buildId, row.revision)
    toast.success(`${row.bizNo ?? row.buildId} 已发布为活动版本`)
    await loadBuilds()
  } catch (e) {
    toast.error(`发布失败：${msg(e, '校验未通过或修订冲突')}`)
  } finally {
    actingId.value = null
  }
}

async function abort(row: GraphBuildDto): Promise<void> {
  if (!(await ask(`中止构建 ${row.bizNo ?? row.buildId}？`, '将清理该批次。', '中止构建', true))) return
  actingId.value = row.buildId
  try {
    await abortGraphBuild(row.buildId, row.revision)
    toast.success(`${row.bizNo ?? row.buildId} 已中止`)
    await loadBuilds()
  } catch (e) {
    toast.error(`中止失败：${msg(e, '状态或修订冲突')}`)
  } finally {
    actingId.value = null
  }
}

async function openGraph(row: GraphBuildDto): Promise<void> {
  selected.value = row
  activeTab.value = 'graph'
  await loadGraph(row.buildId)
}

const buildColumns: TableColumn[] = [
  { key: 'bizNo', title: '构建号', width: '180px', mono: true },
  { key: 'status', title: '状态', width: '100px' },
  { key: 'projection', title: '投影', width: '110px' },
  { key: 'nodeCount', title: '节点', width: '60px', mono: true },
  { key: 'edgeCount', title: '边', width: '60px', mono: true },
  { key: 'revision', title: '修订', width: '60px', mono: true },
  { key: 'publishedAt', title: '发布时间', width: '170px', mono: true },
  { key: 'actions', title: '操作', width: '240px' },
]

function fmt(value: string | null): string {
  return value ? value.replace('T', ' ').slice(0, 19) : '—'
}

function tone(value: string): 'ok' | 'warning' | 'neutral' | 'critical' {
  if (value === 'ACTIVE') return 'ok'
  if (value === 'READY') return 'warning'
  if (value === 'FAILED') return 'critical'
  return 'neutral'
}

/* ---------- 拓扑浏览 ---------- */
const graph = ref<GraphViewDto | null>(null)

/* 图谱 ECharts 渲染数据 */
const savedPreviewGraph = computed(() => {
  const pv = savedPreview.value
  if (!pv) return null
  return {
    nodes: pv.assets.map((a) => ({
      id: a.externalKey,
      name: a.name || a.externalKey,
      group: a.assetType,
    })),
    links: pv.relations.map((r) => ({
      source: r.from, target: r.to,
      label: r.type,
    })),
  }
})
const graphViewChart = computed(() => {
  const g = graph.value
  if (!g || !g.nodes.length) return null
  return {
    nodes: g.nodes.map((n) => ({
      id: String(n.assetId),
      name: n.name || n.assetType,
      group: n.assetType,
    })),
    links: g.edges.map((e) => ({
      source: String(e.fromAssetId),
      target: String(e.toAssetId),
      label: e.relType,
    })),
  }
})
const graphLoading = ref(false)
const graphError = ref('')

async function loadGraph(buildId?: number): Promise<void> {
  graphLoading.value = true
  graphError.value = ''
  try {
    graph.value = await fetchGraphView(buildId)
  } catch (e) {
    graphError.value = msg(e, '拓扑加载失败（图库不可达或无活动版本）')
  } finally {
    graphLoading.value = false
  }
}

const graphColumns: TableColumn[] = [
  { key: 'assetId', title: '对象标识', width: '140px', mono: true },
  { key: 'assetType', title: '类型', width: '150px' },
  { key: 'name', title: '名称', width: '240px' },
  { key: 'environment', title: '环境', width: '110px' },
]

const currentStep = computed(() => {
  const b = selected.value
  if (!b) return 1
  if (b.projection === 'ACTIVE') return 5
  if (b.status === 'FAILED' || b.status === 'ABORTED') return 6
  if (b.projection === 'SUPERSEDED') return 7
  if (b.status === 'READY') return 4
  if (b.status === 'VALIDATING') return 3
  return 2
})
</script>

<template>
  <ListPageTemplate
    v-model:page="page"
    title="图谱构建"
    :total="total"
    :page-size="pageSize"
    :loading="loading"
    @update:page="loadBuilds"
  >
    <template #actions>
      <BaseButton @click="openHookDrawer">推送接入</BaseButton>
      <BaseButton v-if="activeTab === 'sources'" type="primary" @click="openSourceCreate">
        新建关系接入
      </BaseButton>
      <BaseButton v-else type="primary" :loading="building" @click="runBuild">
        构建并进入 READY
      </BaseButton>
    </template>

    <div class="topo">
    <!-- 七步发布流程（仅高级 YAML 模式） -->
    <ol v-if="showAdvanced && activeTab !== 'sources'" class="steps">
      <li v-for="(s, i) in STEPS" :key="s" :class="{ on: currentStep === i + 1, done: currentStep > i + 1 }">
        <span class="idx">{{ i + 1 }}</span><span class="txt">{{ s }}</span>
      </li>
    </ol>

    <div class="tabs">
      <button
        v-for="t in visibleTabs"
        :key="t.key"
        type="button"
        class="tab"
        :class="{ on: activeTab === t.key }"
        @click="activeTab = t.key; t.key === 'graph' && loadGraph(selected?.buildId)"
      >
        {{ t.label }}
      </button>
      <label class="advanced-toggle" title="手工编辑 YAML 仅用于批量导入或调试">
        <input v-model="showAdvanced" type="checkbox" />
        高级模式
      </label>
      <ErrorState v-if="error" :text="error" @retry="loadBuilds" />
    </div>

    <!-- 关系接入（推荐） -->
    <section v-show="activeTab === 'sources'" class="pane">
      <p class="lead">
        从数据库表或接口读取“起点-终点-关系”，自动生成图谱边；不需要写 YAML。
        关系类型限定为依赖 / 调用 / 部署于 / 包含 / 连接，节点类型沿用六类运维对象。
      </p>
      <div class="actions">
        <BaseButton :loading="sourcesLoading" @click="loadSources">刷新</BaseButton>
        <span class="hint">配置只保存映射，不保存业务数据行；每次构建实时取数（最多 500 行）。</span>
      </div>
      <ErrorState v-if="sourcesError" :text="sourcesError" @retry="loadSources" />
      <BaseTable
        :columns="[
          { key: 'name', title: '名称', width: '200px' },
          { key: 'kind', title: '来源', width: '90px' },
          { key: 'datasourceId', title: '数据源', width: '180px' },
          { key: 'mapping', title: '字段映射', width: '260px', mono: true },
          { key: 'status', title: '状态', width: '90px' },
          { key: 'actions', title: '操作', width: '260px' },
        ]"
        :rows="sources"
        row-key="relationSourceId"
        :loading="sourcesLoading"
      >
        <template #cell-kind="{ value }">
          {{ value === 'TABLE' ? '库表' : value === 'HTTP' ? '接口' : value }}
        </template>
        <template #cell-datasourceId="{ value }">{{ datasourceName(Number(value)) }}</template>
        <template #cell-mapping="{ row }">
          <span class="mono">
            {{ mapText(row as GraphRelationSourceDto, 'fromField') }}
            → {{ mapText(row as GraphRelationSourceDto, 'toField') }}
            · {{ mapText(row as GraphRelationSourceDto, 'type') }}
          </span>
        </template>
        <template #cell-status="{ value }">
          <StatusTag :tone="value === 'ACTIVE' ? 'ok' : 'neutral'"
                     :text="labelOf(RELATION_SOURCE_STATUS_LABELS, value)" />
        </template>
        <template #cell-actions="{ row }">
          <div class="row-actions">
            <BaseButton :loading="sourceBusy === (row as GraphRelationSourceDto).relationSourceId"
                        @click="previewSaved(row as GraphRelationSourceDto)">预览</BaseButton>
            <BaseButton type="primary"
                        :loading="sourceBusy === (row as GraphRelationSourceDto).relationSourceId"
                        @click="buildSaved(row as GraphRelationSourceDto)">构建并发布</BaseButton>
            <MoreActions
              :actions="[
                { label: '编辑', onClick: () => openSourceEdit(row as GraphRelationSourceDto) },
                { label: '删除', danger: true, onClick: () => removeSource(row as GraphRelationSourceDto) },
              ]"
            />
          </div>
        </template>
        <template #empty>
          <EmptyState text="还没有关系接入，点右上角「新建关系接入」从库表或接口生成" />
        </template>
      </BaseTable>

      <div v-if="savedPreview" class="saved-preview">
        <div class="summary">
          <b>{{ previewTarget?.name }}</b>
          <span>读取 {{ savedPreview.summary.rowsRead }} 行</span>
          <span>节点 {{ savedPreview.summary.assetCount }}</span>
          <span>关系 {{ savedPreview.summary.relationCount }}</span>
          <span>跳过 {{ savedPreview.summary.skippedRows }}</span>
          <StatusTag :tone="savedPreview.readyToBuild ? 'ok' : 'critical'"
                     :text="savedPreview.readyToBuild ? '可构建' : '需要修正'" />
          <BaseButton @click="savedPreview = null">收起</BaseButton>
        </div>
        <GraphEchart
          v-if="savedPreviewGraph"
          :nodes="savedPreviewGraph.nodes"
          :links="savedPreviewGraph.links"
          :height="360"
        />
        <div v-if="savedPreview.issues.length" class="issues">
          <ul>
            <li v-for="(it, i) in savedPreview.issues.slice(0, 8)" :key="i">
              <code>{{ it.code }}</code> {{ it.path }} — {{ it.message }}
            </li>
          </ul>
        </div>
        <BaseTable
          v-if="savedPreview.relations.length"
          :columns="[
            { key: 'type', title: '关系', width: '140px' },
            { key: 'from', title: '起点', width: '240px', mono: true },
            { key: 'to', title: '终点', width: '240px', mono: true },
            { key: 'environment', title: '环境', width: '120px' },
          ]"
          :rows="savedPreview.relations.slice(0, 20)"
          row-key="from"
        />
      </div>
    </section>

    <!-- 数据预览 -->
    <section v-show="activeTab === 'preview'" class="pane">
      <textarea v-model="yamlText" class="editor" rows="18" spellcheck="false" />
      <div class="actions">
        <BaseButton type="primary" :loading="previewing" @click="runPreview">解析预览</BaseButton>
        <BaseButton :loading="building" @click="runBuild">构建（不发布）</BaseButton>
        <span class="hint">预览只读：不建构建记录、不写 Neo4j；构建后进入 READY，发布需显式授权。</span>
      </div>
      <p v-if="previewError" class="err" role="alert">{{ previewError }}</p>
      <div v-if="preview" class="summary">
        <span>对象 {{ preview.summary.assetCount }}</span>
        <span>关系 {{ preview.summary.relationCount }}</span>
        <span>问题 {{ preview.summary.issueCount }}</span>
        <StatusTag :tone="preview.readyToBuild ? 'ok' : 'critical'" :text="preview.readyToBuild ? '可构建' : '存在问题'" />
      </div>
    </section>

    <!-- 节点对象 -->
    <section v-show="activeTab === 'match'" class="pane">
      <EmptyState v-if="!preview" text="先在「数据预览」解析 YAML" />
      <BaseTable
        v-else
        :columns="[
          { key: 'externalKey', title: '外部唯一键', width: '220px', mono: true },
          { key: 'assetType', title: '类型', width: '150px' },
          { key: 'name', title: '名称', width: '200px' },
          { key: 'environment', title: '环境', width: '110px' },
          { key: 'objectId', title: '对象标识', width: '150px', mono: true },
        ]"
        :rows="preview.assets"
        row-key="externalKey"
      />
      <div v-if="preview?.issues.length" class="issues">
        <h4>校验问题</h4>
        <ul>
          <li v-for="(it, i) in preview.issues" :key="i">
            <code>{{ it.code }}</code><span class="mono">{{ it.path }}</span> — {{ it.message }}
          </li>
        </ul>
      </div>
    </section>

    <!-- 关系预览 -->
    <section v-show="activeTab === 'relations'" class="pane">
      <EmptyState v-if="!preview" text="先在「数据预览」解析 YAML" />
      <BaseTable
        v-else
        :columns="[
          { key: 'type', title: '关系', width: '150px' },
          { key: 'from', title: '起点', width: '220px', mono: true },
          { key: 'to', title: '终点', width: '220px', mono: true },
          { key: 'environment', title: '环境', width: '120px' },
          { key: 'faultPropagate', title: '故障传播', width: '100px' },
          { key: 'valid', title: '校验', width: '90px' },
        ]"
        :rows="preview.relations"
        row-key="from"
      >
        <template #cell-valid="{ value }">
          <StatusTag :tone="value ? 'ok' : 'critical'" :text="value ? '通过' : '失败'" />
        </template>
        <template #cell-faultPropagate="{ value }">{{ value ? '是' : '否' }}</template>
      </BaseTable>
    </section>

    <!-- 构建记录 -->
    <section v-show="activeTab === 'builds'" class="pane">
      <div class="actions">
        <label class="filter">
          <span class="label">状态</span>
          <select v-model="statusFilter" class="filter-select filter-select--status" @change="page = 1; loadBuilds()">
            <option value="">全部</option>
            <option value="BUILDING">构建中</option>
            <option value="READY">就绪</option>
            <option value="FAILED">失败</option>
            <option value="ABORTED">已中止</option>
            <option value="PURGED">已清理</option>
          </select>
        </label>
        <BaseButton @click="loadBuilds">刷新</BaseButton>
      </div>
      <BaseTable :columns="buildColumns" :rows="builds" row-key="buildId" :loading="loading">
        <template #cell-status="{ value }">
          <StatusTag :tone="tone(String(value))" :text="labelOf(GRAPH_STATUS_LABELS, value)" />
        </template>
        <template #cell-projection="{ value }">
          <StatusTag :tone="tone(String(value))" :text="labelOf(GRAPH_STATUS_LABELS, value)" />
        </template>
        <template #cell-publishedAt="{ value }">
          <span class="mono">{{ fmt(value as string | null) }}</span>
        </template>
        <template #cell-actions="{ row }">
          <div class="row-actions">
            <BaseButton @click="openGraph(row as GraphBuildDto)">浏览</BaseButton>
            <BaseButton
              v-if="(row as GraphBuildDto).status === 'READY' && (row as GraphBuildDto).projection !== 'ACTIVE'"
              type="primary"
              :loading="actingId === (row as GraphBuildDto).buildId"
              @click="publish(row as GraphBuildDto)"
            >
              发布
            </BaseButton>
            <MoreActions
              v-if="['READY', 'BUILDING'].includes((row as GraphBuildDto).status)"
              :actions="[
                { label: '中止', danger: true, onClick: () => abort(row as GraphBuildDto) },
              ]"
            />
          </div>
        </template>
        <template #empty>
          <EmptyState text="暂无构建记录" />
        </template>
      </BaseTable>
    </section>

    <!-- 拓扑浏览 -->
    <section v-show="activeTab === 'graph'" class="pane">
      <div class="actions">
        <label class="filter">
          <span class="label">构建</span>
          <select
            :value="graph?.buildId ?? ''"
            class="filter-select filter-select--build"
            @change="loadGraph(Number(($event.target as HTMLSelectElement).value) || undefined)"
          >
            <option value="">活动版本</option>
            <option v-for="b in builds" :key="b.buildId" :value="b.buildId">
              {{ b.bizNo ?? b.buildId }} · {{ b.projection }}
            </option>
          </select>
        </label>
        <BaseButton :loading="graphLoading" @click="loadGraph(selected?.buildId)">加载拓扑</BaseButton>
        <span v-if="graph" class="hint">
          build_id={{ graph.buildId ?? '—' }} · {{ graph.nodeCount }} 节点 / {{ graph.edgeCount }} 边
          <em v-if="graph.truncated">（已截断，上限 500）</em>
        </span>
      </div>
      <ErrorState v-if="graphError" :text="graphError" @retry="loadGraph(selected?.buildId)" />
      <template v-else-if="graph">
        <GraphEchart
          v-if="graphViewChart && graphViewChart.nodes.length"
          :nodes="graphViewChart.nodes"
          :links="graphViewChart.links"
          :height="460"
        />
        <h4 class="sub">节点（{{ graph.nodes.length }}）</h4>
        <BaseTable :columns="graphColumns" :rows="graph.nodes" row-key="assetId" :loading="graphLoading">
          <template #empty>
            <EmptyState text="该版本没有节点（图库不可达或批次已清理）" />
          </template>
        </BaseTable>
        <h4 class="sub">关系（{{ graph.edges.length }}）</h4>
        <BaseTable
          :columns="[
            { key: 'fromAssetId', title: '起点对象标识', width: '160px', mono: true },
            { key: 'toAssetId', title: '终点对象标识', width: '160px', mono: true },
            { key: 'relType', title: '关系', width: '160px' },
            { key: 'faultPropagate', title: '故障传播', width: '100px' },
          ]"
          :rows="graph.edges"
          row-key="fromAssetId"
        >
          <template #cell-faultPropagate="{ value }">{{ value ? '是' : '否' }}</template>
        </BaseTable>
      </template>
    </section>

    <RelationSourceWizard
      v-model:open="wizardOpen"
      :datasources="datasources"
      :editing="wizardEditing"
      @done="onSourceDone"
    />
    </div>
    <BaseDrawer v-model:open="hookOpen" title="推送接入（webhook）" :width="640">
    <p class="hook-hint">不知道上游会推什么格式？没关系——<b>先创建配置，把地址和令牌发给上游</b>。等上游推送一次后，回来点「用最近推送配置映射」——平台会拉出他们实际推的数据，可点「AI 智能识别」自动配好字段，也可手动下拉选择。如果已经拿到样例 JSON，也可以直接粘贴解析。</p>

    <label class="hook-field">
      <span>上游数据样例（可选——已有样例就粘贴解析；没有可跳过，先创建配置）</span>
      <textarea v-model="hookSample" rows="7" class="hook-sample" placeholder='把上游给你的 JSON 原样粘进来，例如：&#10;{"data": {"list": [{"app": "订单系统", "depends": "支付服务"}]}}' />
    </label>
    <div class="hook-sample-actions">
      <input type="file" accept=".json,.txt" @change="readHookFile" />
      <div class="row-actions">
        <BaseButton type="primary" :loading="hookAiLoading" @click="aiMapping">AI 智能识别</BaseButton>
        <BaseButton @click="parseSampleJson">手动解析</BaseButton>
      </div>
    </div>
    <p v-if="hookParsed" class="hook-ok">✓ 解析成功：识别到 {{ hookParsed.rows }} 行数据、字段：{{ hookParsed.fields.join('、') }}</p>

    <template v-if="hookParsed">
      <label class="hook-field">
        <span>第二步 · 选字段：哪一列是"起点"（发起方）</span>
        <select v-model="hookForm.fromField">
          <option v-for="f in hookParsed.fields" :key="'f' + f" :value="f">{{ f }}</option>
        </select>
      </label>
      <label class="hook-field">
        <span>哪一列是"终点"（被依赖方）</span>
        <select v-model="hookForm.toField">
          <option v-for="f in hookParsed.fields" :key="'t' + f" :value="f">{{ f }}</option>
        </select>
      </label>
      <label class="hook-field">
        <span>哪一列表示关系类型（没有就选"不使用"）</span>
        <select v-model="hookForm.typeField">
          <option value="">不使用（统一按默认类型）</option>
          <option v-for="f in hookParsed.fields" :key="'tf' + f" :value="f">{{ f }}</option>
        </select>
      </label>
      <div class="hook-two">
        <label class="hook-field">
          <span>默认关系类型</span>
          <select v-model="hookForm.type">
            <option>DEPENDS_ON</option><option>CALLS</option><option>DEPLOYED_ON</option>
            <option>CONTAINS</option><option>CONNECTS_TO</option>
          </select>
        </label>
        <label class="hook-field">
          <span>对象类型</span>
          <select v-model="hookForm.assetType">
            <option>Service</option><option>Application</option><option>BusinessSystem</option>
            <option>Host</option><option>DatabaseInstance</option><option>Middleware</option>
          </select>
        </label>
      </div>
      <label class="check"><input v-model="hookForm.publish" type="checkbox" />推送后自动发布（不勾则生成草稿，由你在平台人工确认）</label>
    </template>

    <div class="hook-sep" />
    <div class="hook-form">
      <label class="hook-field"><span>第三步 · 配置名称</span><input v-model="hookForm.name" placeholder="如：CMDB配置同步" /></label>
      <label class="hook-field"><span>推送标识（自动生成推送地址用）</span><input v-model="hookForm.code" placeholder="如：cmdb" /></label>
      <label class="hook-field"><span>数据路径（解析时自动填入，一般不用改）</span><input v-model="hookForm.path" /></label>
      <BaseButton v-if="hookEditingId" type="primary" @click="saveMapping">保存映射到「{{ hookEditingName }}」</BaseButton>
    </div>
    <div class="hook-list">
      <div v-for="item in hookList" :key="item.webhookSourceId" class="hook-item">
        <div class="hook-item-main">
          <span><b>{{ item.name }}</b> <code>/api/v1/ingest/graph/{{ item.code }}</code></span>
          <span class="hook-state" :class="{ pending: !item.mappingReady }">
            {{ item.mappingReady ? '映射已配置' : '待配置映射' }}
          </span>
        </div>
        <div class="row-actions">
          <BaseButton v-if="!item.mappingReady" @click="loadLastPayload(item.webhookSourceId)">用最近推送配置映射</BaseButton>
          <BaseButton v-else @click="loadLastPayload(item.webhookSourceId)">调整映射</BaseButton>
          <BaseButton @click="removeHook(item.webhookSourceId)">删除</BaseButton>
        </div>
      </div>
      <p v-if="!hookList.length" class="hint">还没有推送配置</p>
    </div>
    <template #footer>
      <BaseButton @click="hookOpen = false">关闭</BaseButton>
      <BaseButton type="primary" :loading="hookCreating" @click="createHook">创建配置</BaseButton>
    </template>
  </BaseDrawer>
</ListPageTemplate>
</template>

<style scoped>
.hook-item-main { display: flex; flex-direction: column; gap: 4px; }
.hook-state { font-size: 12px; color: var(--ok); }
.hook-state.pending { color: var(--sev); }

.hook-field { display: flex; flex-direction: column; gap: 5px; margin-bottom: 10px; }
.hook-field span { font-size: 12.5px; color: var(--txt-2); }
.hook-field input, .hook-field select, .hook-field textarea { height: 32px; padding: 0 10px; border: 1px solid var(--line); border-radius: 8px; background: var(--panel); color: var(--txt); font-size: 13px; }
.hook-field textarea { height: auto; min-height: 110px; padding: 8px; font: 12px var(--font-mono); line-height: 1.5; resize: vertical; }
.hook-sample-actions { display: flex; justify-content: space-between; align-items: center; gap: 10px; margin-bottom: 10px; }
.hook-ok { margin-bottom: 10px; font-size: 12.5px; color: var(--ok); }
.hook-two { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
.hook-sep { height: 1px; background: var(--line); margin: 14px 0; }

.hook-hint { margin-bottom: 12px; font-size: 12.5px; color: var(--txt-3); }
.hook-created { margin-bottom: 14px; padding: 10px; border: 1px solid var(--ok); border-radius: 8px; font-size: 12.5px; }
.hook-line { margin-top: 6px; }
.hook-line code { word-break: break-all; }
.hook-form { display: flex; flex-direction: column; gap: 10px; margin-bottom: 14px; }
.hook-item { display: flex; justify-content: space-between; align-items: center; padding: 8px 0; border-bottom: 1px solid var(--line); font-size: 12.5px; }

.topo {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 0 16px 24px;
}
.steps {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 6px;
  list-style: none;
  margin: 0;
  padding: 10px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--panel);
}
.steps li {
  display: flex;
  gap: 8px;
  align-items: flex-start;
  font-size: 12px;
  color: var(--txt-3);
  padding: 6px 8px;
  border-radius: 6px;
}
.steps li.on {
  background: var(--acc-12);
  color: var(--txt);
}
.steps li.done {
  color: var(--txt-2);
}
.steps .idx {
  flex: none;
  width: 18px;
  height: 18px;
  border-radius: 50%;
  border: 1px solid var(--line);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font: 11px var(--font-mono);
}
.tabs {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.tab {
  height: 32px;
  padding: 0 12px;
  border-radius: 6px;
  border: 1px solid var(--line);
  background: transparent;
  color: var(--txt-2);
  font-size: 12.5px;
  cursor: pointer;
}
.tab.on {
  background: var(--acc-12);
  color: var(--txt);
  border-color: var(--line-hi);
}
.advanced-toggle {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  margin-left: auto;
  color: var(--txt-3);
  font-size: 12px;
  cursor: pointer;
  user-select: none;
}
.advanced-toggle input {
  accent-color: var(--acc);
}
.pane {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.editor {
  width: 100%;
  padding: 10px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--panel-2);
  color: var(--txt);
  font: 12px/1.55 var(--font-mono);
  resize: vertical;
}
.actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.filter {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}
.label {
  font-size: 12px;
  color: var(--txt-2);
}
.page .filter select.filter-select--status { width: 98px; }
.page .filter select.filter-select--build { width: 132px; }
.page .filter select {
  width: auto;
  min-width: 0;
  height: 36px;
  min-height: 36px;
  line-height: normal;
  padding: 0 30px 0 12px;
  text-align: left;
  font-size: 12.5px;
  font-weight: 400;
  border-radius: 10px;
  border: 1px solid var(--field-edge, var(--line));
  background-color: var(--field-bg, var(--panel-2));
  background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='12' viewBox='0 0 16 16' fill='none' stroke='%238d97a9' stroke-width='1.8' stroke-linecap='round'%3E%3Cpath d='M4 6l4 4 4-4'/%3E%3C/svg%3E");
  background-repeat: no-repeat;
  background-position: right 12px center;
  appearance: none;
  -webkit-appearance: none;
  cursor: pointer;
  color: var(--txt);
}
.hint {
  font-size: 12px;
  color: var(--txt-3);
}
.err {
  font-size: 12px;
  color: var(--sev);
}
.summary {
  display: flex;
  align-items: center;
  gap: 14px;
  font-size: 12.5px;
  color: var(--txt-2);
  flex-wrap: wrap;
}
.issues {
  border: 1px solid var(--sev);
  border-radius: 8px;
  padding: 10px;
  font-size: 12px;
  color: var(--txt-2);
}
.issues ul {
  margin: 6px 0 0;
  padding-left: 18px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.issues code {
  font-family: var(--font-mono);
  margin-right: 6px;
  color: var(--txt);
}
.lead {
  margin: 0;
  padding: 10px 12px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--panel);
  font-size: 12.5px;
  line-height: 1.7;
  color: var(--txt-2);
}
.saved-preview {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--panel-2);
}
.saved-preview .issues {
  padding: 8px 10px;
}
.row-actions {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  justify-content: flex-start;
}
.sub {
  margin: 6px 0 0;
  font-size: 13px;
  color: var(--txt);
}
</style>
