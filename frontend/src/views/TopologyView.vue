<script setup lang="ts">
/* M3-03 图谱构建工作台：数据预览 / 资产匹配 / 关系预览 / 构建记录 / 拓扑浏览 五 Tab
 * + 七步发布流程提示（构建→写批次→校验→切换指针→查询带 build_id→失败清理→旧版本清理）。
 * 后端：core/api/v1/topology.py + core/modules/topology/service.py */
import { computed, onMounted, ref } from 'vue'
import ListPageTemplate from '@/views/templates/ListPageTemplate.vue'
import BaseTable, { type TableColumn } from '@/components/ui/BaseTable.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import StatusTag from '@/components/ui/StatusTag.vue'
import EmptyState from '@/components/ui/EmptyState.vue'
import ErrorState from '@/components/ui/ErrorState.vue'
import { ASSET_MATCH_ACTION_LABELS, GRAPH_STATUS_LABELS, labelOf } from '@/utils/labels'
import {
  abortGraphBuild,
  fetchGraphBuilds,
  fetchGraphView,
  importTopology,
  previewTopology,
  publishGraphBuild,
} from '@/api/endpoints'
import type {
  GraphBuildDto,
  GraphViewDto,
  TopologyPreviewDto,
} from '@/api/types'

type TabKey = 'preview' | 'match' | 'relations' | 'builds' | 'graph'

const TABS: Array<{ key: TabKey; label: string }> = [
  { key: 'preview', label: '数据预览' },
  { key: 'match', label: '资产匹配' },
  { key: 'relations', label: '关系预览' },
  { key: 'builds', label: '构建记录' },
  { key: 'graph', label: '拓扑浏览' },
]

const STEPS = [
  '创建 BUILDING 构建记录',
  'Neo4j 写入带 build_id 的待发布批次',
  '校验节点/边数量与关系完整性',
  '事务内切换活动版本指针',
  '新查询统一携带活动 build_id',
  '失败/中止：清理批次并登记孤立批次',
  '旧版本按引用检查与保留期清理',
]

const activeTab = ref<TabKey>('preview')
const notice = ref('')
const error = ref('')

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
  notice.value = ''
  try {
    preview.value = await previewTopology(yamlText.value)
    activeTab.value = 'match'
    notice.value = `预览完成：资产 ${preview.value.summary.assetCount}、关系 ${preview.value.summary.relationCount}`
  } catch (e) {
    previewError.value = msg(e, '预览失败')
  } finally {
    previewing.value = false
  }
}

async function runBuild(): Promise<void> {
  building.value = true
  previewError.value = ''
  notice.value = ''
  try {
    const built = await importTopology(yamlText.value, false)
    notice.value = `构建 ${built.bizNo ?? built.buildId} 已完成：${built.status}（${built.nodeCount} 节点 / ${built.edgeCount} 边）`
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
const pageSize = 20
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
onMounted(loadBuilds)

async function publish(row: GraphBuildDto): Promise<void> {
  actingId.value = row.buildId
  notice.value = ''
  try {
    await publishGraphBuild(row.buildId, row.revision)
    notice.value = `${row.bizNo ?? row.buildId} 已发布为活动版本`
    await loadBuilds()
  } catch (e) {
    notice.value = `发布失败：${msg(e, '校验未通过或修订冲突')}`
  } finally {
    actingId.value = null
  }
}

async function abort(row: GraphBuildDto): Promise<void> {
  if (!window.confirm(`确认中止构建 ${row.bizNo ?? row.buildId}？将清理该批次。`)) return
  actingId.value = row.buildId
  notice.value = ''
  try {
    await abortGraphBuild(row.buildId, row.revision)
    notice.value = `${row.bizNo ?? row.buildId} 已中止`
    await loadBuilds()
  } catch (e) {
    notice.value = `中止失败：${msg(e, '状态或修订冲突')}`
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
  { key: 'assetId', title: '资产 ID', width: '90px', mono: true },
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
      <BaseButton type="primary" :loading="building" @click="runBuild">构建并进入 READY</BaseButton>
    </template>

    <div class="topo">
    <!-- 七步发布流程 -->
    <ol class="steps">
      <li v-for="(s, i) in STEPS" :key="s" :class="{ on: currentStep === i + 1, done: currentStep > i + 1 }">
        <span class="idx">{{ i + 1 }}</span><span class="txt">{{ s }}</span>
      </li>
    </ol>

    <div class="tabs">
      <button
        v-for="t in TABS"
        :key="t.key"
        type="button"
        class="tab"
        :class="{ on: activeTab === t.key }"
        @click="activeTab = t.key; t.key === 'graph' && loadGraph(selected?.buildId)"
      >
        {{ t.label }}
      </button>
      <span v-if="notice" class="notice">{{ notice }}</span>
      <ErrorState v-if="error" :text="error" @retry="loadBuilds" />
    </div>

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
        <span>资产 {{ preview.summary.assetCount }}</span>
        <span>关系 {{ preview.summary.relationCount }}</span>
        <span>复用 {{ preview.summary.matchedCount }}</span>
        <span>新建 {{ preview.summary.newCount }}</span>
        <span>问题 {{ preview.summary.issueCount }}</span>
        <StatusTag :tone="preview.readyToBuild ? 'ok' : 'critical'" :text="preview.readyToBuild ? '可构建' : '存在问题'" />
      </div>
    </section>

    <!-- 资产匹配 -->
    <section v-show="activeTab === 'match'" class="pane">
      <EmptyState v-if="!preview" text="先在「数据预览」解析 YAML" />
      <BaseTable
        v-else
        :columns="[
          { key: 'action', title: '动作', width: '90px' },
          { key: 'externalKey', title: '外部唯一键', width: '220px', mono: true },
          { key: 'assetType', title: '类型', width: '150px' },
          { key: 'name', title: '名称', width: '200px' },
          { key: 'environment', title: '环境', width: '110px' },
          { key: 'assetId', title: '匹配 asset_id', width: '130px', mono: true },
        ]"
        :rows="preview.assets"
        row-key="externalKey"
      >
        <template #cell-action="{ value }">
          <StatusTag :tone="value === 'REUSE' ? 'ok' : 'warning'" :text="labelOf(ASSET_MATCH_ACTION_LABELS, value)" />
        </template>
      </BaseTable>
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
          <select v-model="statusFilter" @change="page = 1; loadBuilds()">
            <option value="">全部</option>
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
            <BaseButton
              v-if="['READY', 'BUILDING'].includes((row as GraphBuildDto).status)"
              type="danger"
              :loading="actingId === (row as GraphBuildDto).buildId"
              @click="abort(row as GraphBuildDto)"
            >
              中止
            </BaseButton>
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
        <BaseTable :columns="graphColumns" :rows="graph.nodes" row-key="assetId" :loading="graphLoading">
          <template #empty>
            <EmptyState text="该版本没有节点（图库不可达或批次已清理）" />
          </template>
        </BaseTable>
        <h4 class="sub">关系（{{ graph.edges.length }}）</h4>
        <BaseTable
          :columns="[
            { key: 'fromAssetId', title: '起点 asset_id', width: '140px', mono: true },
            { key: 'toAssetId', title: '终点 asset_id', width: '140px', mono: true },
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
    </div>
  </ListPageTemplate>
</template>

<style scoped>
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
  height: 30px;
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
.notice {
  font-size: 12px;
  color: var(--txt-2);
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
  display: flex;
  align-items: center;
  gap: 4px;
}
.label {
  font-size: 12px;
  color: var(--txt-2);
}
.filter select {
  padding: 5px 8px;
  border-radius: 6px;
  border: 1px solid var(--line);
  background: var(--panel-2);
  color: var(--txt);
  font-size: 12.5px;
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
.row-actions {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}
.sub {
  margin: 6px 0 0;
  font-size: 13px;
  color: var(--txt);
}
</style>
