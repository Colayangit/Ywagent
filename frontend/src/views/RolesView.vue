<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useToastStore } from '@/stores/toast'
import AppIcon from '@/components/icons/AppIcon.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseModal from '@/components/ui/BaseModal.vue'
import type { ServiceAuthCatalogDto } from '@/api/types'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseInput from '@/components/ui/BaseInput.vue'
import BaseTable, { type TableColumn } from '@/components/ui/BaseTable.vue'
import MoreActions from '@/components/ui/MoreActions.vue'
import BaseSwitch from '@/components/ui/BaseSwitch.vue'
import StatusTag from '@/components/ui/StatusTag.vue'
import ErrorState from '@/components/ui/ErrorState.vue'
import { COMMON_STATUS_LABELS, labelOf } from '@/utils/labels'
import {
  createRole,
  deleteRole,
  fetchPermissions,
  fetchRolePermissions,
  fetchRoles,
  fetchServiceAuthCatalog,
  fetchRoleAssets,
  fetchServiceAuthDetail,
  saveServiceAuth,
  updateRole,
  type AdminRow,
  type PermissionDto,
} from '@/api/endpoints'

import { useActionConfirm } from '@/composables/useActionConfirm'

const ask = useActionConfirm()

const toast = useToastStore()

const roles = ref<AdminRow[]>([])
const catalog = ref<PermissionDto[]>([])
const loading = ref(false)
const error = ref('')

const columns: TableColumn[] = [
  { key: 'name', title: '角色名称', width: '180px' },
  { key: 'code', title: '编码', width: '200px', mono: true },
  { key: 'permissionCount', title: '功能权限', width: '90px', align: 'right' },
  { key: 'userCount', title: '成员', width: '80px', align: 'right' },
  { key: 'isBuiltin', title: '类型', width: '90px' },
  { key: 'status', title: '状态', width: '96px' },
  { key: 'actions', title: '操作', width: '230px' },
]

const message = (e: unknown, fallback: string) => (e instanceof Error ? e.message : fallback)

async function load(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    const [r, p] = await Promise.all([fetchRoles(), fetchPermissions()])
    roles.value = r
    catalog.value = p
  } catch (e) {
    error.value = message(e, '角色数据加载失败')
  } finally {
    loading.value = false
  }
}
onMounted(load)

/** 手动刷新：清掉上一次的保存提示，避免误导 */
function refresh(): void {
  void load()
}

/* ---------- 角色元信息 ---------- */
const metaOpen = ref(false)
const saving = ref(false)
const editing = ref<AdminRow | null>(null)
const meta = reactive({ code: '', name: '', description: '', status: 'ACTIVE' })

function beginCreate(): void {
  editing.value = null
  Object.assign(meta, { code: '', name: '', description: '', status: 'ACTIVE' })
  metaOpen.value = true
}

function beginEdit(row: AdminRow): void {
  editing.value = row
  Object.assign(meta, {
    code: String(row.code ?? ''),
    name: String(row.name ?? ''),
    description: String(row.description ?? ''),
    status: String(row.status ?? 'ACTIVE'),
  })
  metaOpen.value = true
}

async function saveMeta(): Promise<void> {
  if (!meta.name.trim()) {
    toast.error('请填写角色名称')
    return
  }
  if (!editing.value && !meta.code.trim()) {
    toast.error('请填写角色编码')
    return
  }
  saving.value = true
  try {
    if (editing.value) {
      await updateRole(Number(editing.value.roleId), {
        name: meta.name.trim(),
        description: meta.description.trim() || null,
        status: meta.status,
        expectedRevision: Number(editing.value.revision ?? 1),
      })
      toast.success('角色已更新')
      metaOpen.value = false
      await load()
    } else {
      await createRole({
        code: meta.code.trim(),
        name: meta.name.trim(),
        description: meta.description.trim() || null,
      })
      toast.success('角色已创建，请继续勾选权限')
      metaOpen.value = false
      await load()
      // 新建后直接进入权限配置，省去再点一次「权限」
      const created = roles.value.find((r) => String(r.code) === meta.code.trim())
      if (created) await openPerms(created)
    }
  } catch (e) {
    toast.error(message(e, '保存失败'))
  } finally {
    saving.value = false
  }
}

async function remove(row: AdminRow): Promise<void> {
  if (!(await ask(`删除角色「${row.name}」？`, '有成员或内置角色时后端会拒绝。', '删除角色', true))) return
  try {
    await deleteRole(Number(row.roleId))
    toast.success('角色已删除')
    await load()
  } catch (e) {
    toast.error(message(e, '删除失败'))
  }
}

/* ---------- 权限配置（中文模块分组 + 差异确认） ---------- */
const permOpen = ref(false)
const permLoading = ref(false)
const permSaving = ref(false)
const current = ref<AdminRow | null>(null)
const original = ref<string[]>([])
const selected = ref<string[]>([])
const filter = ref('')
const showCodes = ref(false)
const permError = ref('')
const collapsed = ref<Set<string>>(new Set())

const byCode = computed(() => new Map(catalog.value.map((p) => [p.code, p])))

interface PermissionGroup {
  key: string
  order: number
  items: PermissionDto[]
}

/** 搜索命中：中文名称、说明、权限码任一包含关键字 */
const filteredCatalog = computed(() => {
  const kw = filter.value.trim().toLowerCase()
  if (!kw) return catalog.value
  return catalog.value.filter((p) =>
    p.name.toLowerCase().includes(kw) ||
    p.description.toLowerCase().includes(kw) ||
    p.code.toLowerCase().includes(kw))
})

const groups = computed<PermissionGroup[]>(() => {
  const map = new Map<string, PermissionGroup>()
  for (const p of filteredCatalog.value) {
    const group = map.get(p.group) ?? { key: p.group, order: p.groupOrder ?? 99, items: [] }
    group.items.push(p)
    map.set(p.group, group)
  }
  return [...map.values()].sort((a, b) => a.order - b.order)
})

const moduleCount = computed(() => new Set(catalog.value.map((p) => p.group)).size)
const added = computed(() => selected.value.filter((c) => !original.value.includes(c)))
const removed = computed(() => original.value.filter((c) => !selected.value.includes(c)))
const tabs = [
  { key: 'functions', title: '功能权限', hint: '选择可执行的操作。用户同时拥有多个角色时，权限取并集。' },
  { key: 'assistantIds', title: '智能体', hint: '需要智能体会话权限。对话入口使用当前生效的已发布智能体。' },
  { key: 'knowledgeSetIds', title: '知识库', hint: '按整库授权。召回测试需要知识检索权限，对话检索还需智能体绑定该库并允许知识检索工具。' },
  { key: 'toolSetIds', title: '工具集', hint: '工具还需对应功能权限。绑定工具集的智能体只使用该集合，未绑定时仅使用显式开启的已授权工具。' },
  { key: 'datasourceIds', title: '数据源', hint: '限制智能体可查询的数据库。还需数据查询功能和工具权限。未授权时不可查询。' },
  { key: 'assetIds', title: '数据范围', hint: '控制事件、指标、风险、图谱页面能看到哪些对象。什么都不勾 = 全部可见；勾选了部分对象 = 只能看到这些对象相关的数据。对象来自已发布的图谱和已接入的监控数据。' },
] as const
type Tab = typeof tabs[number]
type Scope = Record<Exclude<Tab['key'], 'functions'>, (string | number)[]>
const activeTab = ref<Tab>(tabs[0])
const resources = ref<ServiceAuthCatalogDto['resources']>()
const scope = ref<Scope>({ assistantIds: [], knowledgeSetIds: [], toolSetIds: [], datasourceIds: [], assetIds: [] })
const initialScope = ref<Scope>(scope.value)
const resourceFilter = ref('')
const choices = computed(() => ({
  datasourceIds: resources.value?.datasources.map(item => ({ id: item.datasourceId, name: item.name, info: '数据源 #' + item.datasourceId, disabled: item.status !== 'ACTIVE' })) ?? [],
  assetIds: resources.value?.assets.map(item => ({ id: item.assetId, name: item.name, info: '', disabled: false })) ?? [],
  assistantIds: resources.value?.assistants.map(item => ({ id: item.configId, name: item.name, info: item.status === 'PUBLISHED' ? '已发布' : item.status === 'DISABLED' ? '已下架' : '草稿', disabled: false })) ?? [],
  knowledgeSetIds: resources.value?.knowledgeSets.map(item => ({ id: item.ksId, name: item.name, info: item.category || '未分类', disabled: item.status !== 'ACTIVE' })) ?? [],
  toolSetIds: resources.value?.toolSets.map(item => ({ id: item.toolSetId, name: item.name, info: item.tools.join('、') || '暂无工具', disabled: item.status !== 'ACTIVE' })) ?? [],
}))
const visibleChoices = computed(() => {
  const key = activeTab.value.key
  if (key === 'functions') return []
  return choices.value[key].filter(item =>
    (item.name + item.info).toLowerCase().includes(resourceFilter.value.trim().toLowerCase()))
})
const resourceChanges = computed(() => tabs.flatMap(tab => {
  const key = tab.key
  if (key === 'functions') return []
  if (scope.value[key].includes('*') !== initialScope.value[key].includes('*')) {
    return [tab.title + (scope.value[key].includes('*') ? '改为全部（含未来新增）' : '取消全部授权，改为仅限勾选项')]
  }
  return choices.value[key].flatMap(item => {
    const on = scope.value[key].includes(item.id)
    if (on === initialScope.value[key].includes(item.id)) return []
    return [(on ? '新增' : '移除') + tab.title + '「' + item.name + '」']
  })
}))
const dirty = computed(() => added.value.length + removed.value.length + resourceChanges.value.length > 0)
let requestId = 0
const assetLoading = ref(false)
const assetWarning = ref('')
let assetsLoaded = false
async function selectTab(tab: Tab) {
  activeTab.value = tab
  resourceFilter.value = ''
  if (tab.key !== 'assetIds' || assetsLoaded || assetLoading.value || !resources.value) return
  const id = requestId
  assetLoading.value = true
  assetWarning.value = ''
  try {
    const result = await fetchRoleAssets()
    if (id !== requestId || !resources.value) return
    const assets = new Map(resources.value.assets.map(a => [a.assetId, a]))
    for (const asset of result.assets) assets.set(asset.assetId, asset)
    resources.value.assets = [...assets.values()]
    assetWarning.value = result.warning || ''
    assetsLoaded = !result.warning
  } catch (error) {
    if (id === requestId) assetWarning.value = message(error, '无法读取对象目录，请重试')
  } finally {
    if (id === requestId) assetLoading.value = false
  }
}
async function closePermissions() {
  if (permSaving.value) return
  if (dirty.value && !(await ask('放弃权限修改？', '本次勾选尚未保存。', '放弃修改', true, '继续编辑'))) return
  requestId++
  permOpen.value = false
}

function isAdded(code: string): boolean {
  return added.value.includes(code)
}
function isRemoved(code: string): boolean {
  return removed.value.includes(code)
}
function nameOf(code: string): string {
  return byCode.value.get(code)?.name ?? code
}
function groupTotal(key: string): number {
  return catalog.value.filter((p) => p.group === key).length
}
function groupSelected(key: string): number {
  return catalog.value.filter((p) => p.group === key && has(p.code)).length
}
function groupAllOn(items: PermissionDto[]): boolean {
  return items.length > 0 && items.every((p) => has(p.code))
}
function isCollapsed(key: string): boolean {
  return !filter.value.trim() && collapsed.value.has(key)
}
function toggleCollapse(key: string): void {
  const next = new Set(collapsed.value)
  if (next.has(key)) next.delete(key)
  else next.add(key)
  collapsed.value = next
}
function expandAll(): void {
  collapsed.value = new Set()
}
function collapseAll(): void {
  collapsed.value = new Set(groups.value.map((g) => g.key))
}

async function openPerms(row: AdminRow): Promise<void> {
  const request = ++requestId
  activeTab.value = tabs[0]
  resources.value = undefined
  assetsLoaded = assetLoading.value = false
  assetWarning.value = ''
  selected.value = []
  original.value = []
  resourceFilter.value = ''
  current.value = row
  permOpen.value = true
  permLoading.value = true
  filter.value = ''
  showCodes.value = false
  permError.value = ''
  try {
    const [codes, directory, detail] = await Promise.all([
      fetchRolePermissions(Number(row.roleId)),
      fetchServiceAuthCatalog(false),
      fetchServiceAuthDetail('ROLE', Number(row.roleId)),
    ])
    if (request !== requestId) return
    resources.value = directory.resources
    for (const id of detail.assetIds) {
      if (!directory.resources.assets.some(a => a.assetId === id)) directory.resources.assets.push({ assetId: id, name: '历史对象 ' + id })
    }
    for (const id of detail.datasourceIds) {
      if (!directory.resources.datasources.some(d => d.datasourceId === id)) directory.resources.datasources.push({ datasourceId: id, name: '历史数据源 ' + id, status: 'DISABLED' })
    }
    scope.value = {
      datasourceIds: detail.wildcardTypes?.includes('DATASOURCE') ? ['*'] : detail.datasourceIds,
      assetIds: detail.wildcardTypes?.includes('ASSET') ? ['*'] : detail.assetIds,
      assistantIds: detail.wildcardTypes?.includes('ASSISTANT') ? ['*'] : detail.assistants.map(item => item.configId),
      knowledgeSetIds: detail.wildcardTypes?.includes('KNOWLEDGE_SET') ? ['*'] : detail.knowledgeSets.map(item => item.ksId),
      toolSetIds: detail.wildcardTypes?.includes('TOOL_SET') ? ['*'] : detail.toolSets.map(item => item.toolSetId),
    }
    initialScope.value = {
      datasourceIds: [...scope.value.datasourceIds], assetIds: [...scope.value.assetIds],
      assistantIds: [...scope.value.assistantIds],
      knowledgeSetIds: [...scope.value.knowledgeSetIds],
      toolSetIds: [...scope.value.toolSetIds],
    }
    original.value = [...codes]
    selected.value = [...codes]
    // 没有任何已选权限的模块默认折叠，减少无关勾选项干扰
    const kept = catalog.value
      .filter((p) => codes.includes(p.code))
      .map((p) => p.group)
    collapsed.value = new Set(
      catalog.value.filter((p) => !kept.includes(p.group)).map((p) => p.group),
    )
  } catch (e) {
    if (request !== requestId) return
    permError.value = message(e, '权限加载失败，请关闭后重试')
  } finally {
    if (request === requestId) permLoading.value = false
  }
}

function has(code: string): boolean {
  return selected.value.includes(code)
}
function toggle(code: string): void {
  const i = selected.value.indexOf(code)
  if (i >= 0) selected.value.splice(i, 1)
  else selected.value.push(code)
}
function toggleGroup(items: PermissionDto[]): void {
  const allOn = groupAllOn(items)
  for (const p of items) {
    if (allOn) {
      const i = selected.value.indexOf(p.code)
      if (i >= 0) selected.value.splice(i, 1)
    } else if (!has(p.code)) {
      selected.value.push(p.code)
    }
  }
}
function clearAll(): void {
  selected.value = []
}

async function savePerms(): Promise<void> {
  if (!current.value || !resources.value || permSaving.value || permLoading.value) return
  if (current.value.code === 'ADMIN' && (!has('identity:manage') || !has('authorization:manage'))) {
    toast.error('管理员必须保留用户管理和角色授权权限')
    return
  }
  permSaving.value = true
  try {
    await saveServiceAuth('ROLE', Number(current.value.roleId), {
      assistantIds: scope.value.assistantIds.includes('*') ? '*' : scope.value.assistantIds.map(Number),
      toolSetIds: scope.value.toolSetIds.includes('*') ? '*' : scope.value.toolSetIds.map(Number),
      knowledgeSetIds: scope.value.knowledgeSetIds.includes('*') ? '*' : scope.value.knowledgeSetIds.map(Number),
      datasourceIds: scope.value.datasourceIds.includes('*') ? '*' : scope.value.datasourceIds.map(Number),
      assetIds: scope.value.assetIds.includes('*') ? '*' : scope.value.assetIds.map(String),
      codes: selected.value, expectedRevision: Number(current.value.revision),
    })
    toast.success('角色权限已保存')
    permOpen.value = false
    await load()
  } catch (e) {
    if ((e as { code?: string }).code === 'COMMON-1409') {
      toast.error('该角色已被其他管理员修改，请关闭后重新打开')
      await load()
    } else toast.error(message(e, '权限保存失败'))
  } finally {
    permSaving.value = false
  }
}
</script>

<template>
  <div class="page">
    <header class="page-head">
      <div>
        <h1 class="page-title">角色与权限</h1>
      </div>
      <div class="head-actions">
        <BaseButton @click="refresh">刷新</BaseButton>
        <BaseButton type="primary" @click="beginCreate">新建角色</BaseButton>
      </div>
    </header>

    <div class="toolbar">
      <span class="total">共 {{ roles.length }} 个角色 · {{ catalog.length }} 项权限 / {{ moduleCount }} 个模块</span>
    </div>

    <ErrorState v-if="error" :text="error" @retry="load" />
    <BaseTable v-else :columns="columns" :rows="roles" :loading="loading" row-key="roleId">
      <template #cell-isBuiltin="{ value, row }">
        <span :class="['tag', value ? 'builtin' : '']">{{ value ? '内置' : String((row as AdminRow).code).startsWith('MIGRATED_') ? '历史专属' : '自定义' }}</span>
      </template>
      <template #cell-status="{ value }">
        <StatusTag :tone="value === 'ACTIVE' ? 'ok' : 'neutral'" :text="labelOf(COMMON_STATUS_LABELS, value)" />
      </template>
      <template #cell-actions="{ row }">
        <span class="ops">
          <BaseButton @click.stop="openPerms(row as AdminRow)">配置权限</BaseButton>
          <BaseButton @click.stop="beginEdit(row as AdminRow)">编辑</BaseButton>
          <MoreActions
            :actions="[
              { label: '删除', danger: true, disabled: Boolean((row as AdminRow).isBuiltin) || (row as AdminRow).code === 'ADMIN', onClick: () => remove(row as AdminRow) },
            ]"
          />
        </span>
      </template>
    </BaseTable>

    <BaseDrawer v-model:open="metaOpen" :title="editing ? '编辑角色' : '新建角色'" :width="560">
      <div class="form">
        <section class="form-sec">
          <div class="fs-title">基本信息</div>
          <div class="grid-2">
            <BaseInput v-model="meta.name" label="角色名称" placeholder="如：值班工程师" />
            <BaseInput
              v-model="meta.code"
              label="角色编码"
              placeholder="唯一编码，如：ops_oncall"
              :disabled="!!editing"
            />
          </div>
          <BaseInput v-model="meta.description" label="说明" placeholder="职责范围（可选）" />
          <div v-if="editing" class="switch-field">
            <span>状态</span>
            <BaseSwitch
              :model-value="meta.status === 'ACTIVE'"
              :disabled="Boolean(editing.isBuiltin) || editing.code === 'ADMIN'"
              label="角色启用状态"
              @change="(v: boolean) => (meta.status = v ? 'ACTIVE' : 'DISABLED')"
            />
            <em>{{ meta.status === 'ACTIVE' ? '启用' : '停用' }}</em>
          </div>
        </section>
        <p v-if="editing?.isBuiltin" class="hint">内置角色不可停用或删除，但可以调整权限。</p>
      </div>
      <template #footer>
        <BaseButton @click="metaOpen = false">取消</BaseButton>
        <BaseButton type="primary" :loading="saving" @click="saveMeta">保存</BaseButton>
      </template>
    </BaseDrawer>

    <BaseModal :open="permOpen" @update:open="closePermissions" :title="`权限配置 · ${current?.name ?? ''}`" :width="900">
      <div class="perm">
        <nav class="permission-tabs" aria-label="授权类别">
          <button v-for="tab in tabs" :key="tab.key" :aria-pressed="activeTab.key === tab.key"
            @click="selectTab(tab)" :disabled="permLoading || !resources">
            {{ tab.title }} <span v-if="resources">{{ tab.key === 'functions' ? selected.length : scope[tab.key].includes('*') ? '全部' : scope[tab.key].length }}</span>
          </button>
        </nav>
        <p class="permission-help">{{ activeTab.hint }}</p>
        <p v-if="permError" class="err" role="alert">{{ permError }}</p>
        <p v-else-if="permLoading" class="hint">正在加载角色权限…</p>
        <template v-else-if="activeTab.key !== 'functions'">
          <p v-if="activeTab.key === 'assetIds'" class="scope-mode" :class="{ limited: scope.assetIds.length > 0 && !scope.assetIds.includes('*') }">
            {{ scope.assetIds.length === 0 || scope.assetIds.includes('*') ? '当前：不限制，可查看全部对象' : `当前：仅限已勾选的 ${scope.assetIds.filter((v) => v !== '*').length} 个对象` }}
          </p>
          <p v-if="activeTab.key === 'assetIds' && assetLoading" class="hint">正在读取对象范围和图谱…</p>
          <p v-if="activeTab.key === 'assetIds' && assetWarning" role="alert">
            {{ assetWarning }} <button @click="selectTab(activeTab)">重试</button>
          </p>
          <label class="check">
            <input type="checkbox" :checked="scope[activeTab.key].includes('*')"
              @change="scope[activeTab.key] = ($event.target as HTMLInputElement).checked ? ['*'] : []" />
            全部{{ activeTab.title }}（含未来新增，取消后需重新勾选）
          </label>
          <template v-if="!scope[activeTab.key].includes('*')">
          <BaseInput v-model="resourceFilter" :placeholder="'搜索' + activeTab.title" />
          <div class="resource-grid">
            <label v-for="item in visibleChoices" :key="item.id" class="check">
              <input v-model="scope[activeTab.key]" type="checkbox" :value="item.id"
                :disabled="item.disabled && !scope[activeTab.key].includes(item.id)" />
              <span class="text"><strong>{{ item.name }}</strong>
                <span class="desc">{{ item.disabled ? '已停用 · ' : '' }}{{ item.info }}</span>
              </span>
            </label>
            <p v-if="activeTab.key === 'assetIds' && !assetLoading && !visibleChoices.length" class="hint">
            暂无可授权的对象。对象来自「已发布的图谱」和「已接入的监控数据」（事件、指标、风险）——发布图谱或接入真实监控后，对象会自动出现在这里。
          </p>
          <p v-else-if="!visibleChoices.length" class="hint">暂无匹配的{{ activeTab.title }}</p>
          </div>
          </template>
        </template>
        <template v-else>
        <div class="perm-head">
          <BaseInput v-model="filter" label="搜索权限" placeholder="输入中文名称、说明或权限码" />
          <span class="count">已选 <b>{{ selected.length }}</b> / {{ catalog.length }}</span>
        </div>
        <div class="perm-tools">
          <span class="muted">按功能模块分组，勾选后右侧可确认变更</span>
          <label class="switch"><input v-model="showCodes" type="checkbox" />显示权限码</label>
          <button type="button" class="link" @click="expandAll">展开全部</button>
          <button type="button" class="link" @click="collapseAll">收起全部</button>
          <button type="button" class="link danger" :disabled="selected.length === 0" @click="clearAll">清空</button>
        </div>
        <p v-if="groups.length === 0" class="hint">没有匹配的权限，换个关键字试试。</p>
        <div v-else class="groups">
          <section v-for="group in groups" :key="group.key" class="group">
            <header @click="toggleCollapse(group.key)">
              <AppIcon :name="isCollapsed(group.key) ? 'chevronRight' : 'chevronDown'" :size="14" />
              <strong>{{ group.key }}</strong>
              <span class="gcount">{{ groupSelected(group.key) }}/{{ groupTotal(group.key) }}</span>
              <button type="button" class="link" @click.stop="toggleGroup(group.items)">
                {{ groupAllOn(group.items) ? '全不选' : '全选' }}
              </button>
            </header>
            <div v-if="!isCollapsed(group.key)" class="checks">
              <label
                v-for="p in group.items"
                :key="p.code"
                :class="['check', { on: has(p.code), diffAdd: isAdded(p.code), diffDel: isRemoved(p.code) }]"
              >
                <input type="checkbox" :checked="has(p.code)" @change="toggle(p.code)" />
                <span class="text">
                  <span class="name">{{ p.name }}</span>
                  <span v-if="p.description" class="desc">{{ p.description }}</span>
                </span>
                <code v-if="showCodes" class="code" :title="p.code">{{ p.code }}</code>
              </label>
            </div>
          </section>
        </div>
        </template>
        <section v-if="resources && dirty" class="diff">
          <div v-for="change in resourceChanges" :key="change">{{ change }}</div>
          <strong>功能权限变更</strong>
          <div class="diff-row">
            <span class="add-label">新增 {{ added.length }}</span>
            <span v-if="added.length === 0" class="muted">—</span>
            <span v-else class="chips">
              <span v-for="code in added" :key="code" class="chip add" :title="code">{{ nameOf(code) }}</span>
            </span>
          </div>
          <div class="diff-row">
            <span class="del-label">移除 {{ removed.length }}</span>
            <span v-if="removed.length === 0" class="muted">—</span>
            <span v-else class="chips">
              <span v-for="code in removed" :key="code" class="chip del" :title="code">{{ nameOf(code) }}</span>
            </span>
          </div>
        </section>
      </div>
      <template #footer>
        <BaseButton @click="closePermissions">取消</BaseButton>
        <BaseButton type="primary" :loading="permSaving" :disabled="!dirty || !resources || permLoading" @click="savePerms">
          确认保存
        </BaseButton>
      </template>
    </BaseModal>
  </div>
</template>

<style scoped>
.scope-mode {
  margin-bottom: 10px;
  padding: 8px 12px;
  border-radius: 8px;
  background: var(--panel-2);
  font-size: 12.5px;
  color: var(--txt-2);
}
.scope-mode.limited {
  border-left: 3px solid var(--acc);
  color: var(--txt);
}

.page { width: 100%; }
.page-kicker { margin-bottom: 6px; color: var(--acc); font: 9.5px/1 var(--font-mono); letter-spacing: 0.18em; text-transform: uppercase; }
.head-actions { display: flex; align-items: center; gap: 8px; justify-content: flex-end; }
.toolbar { display: flex; align-items: center; gap: 12px; }
.total { color: var(--txt-3); font-size: 11.5px; font-family: var(--font-mono); }
.tag { padding: 2px 7px; border: 1px solid var(--line); border-radius: 999px; color: var(--txt-3); font-size: 10.5px; }
.tag.builtin { border-color: var(--line); color: var(--acc); background: var(--acc-12); }
.ops { display: inline-flex; gap: 6px; }
.form { display: flex; flex-direction: column; gap: 16px; }
.form-sec {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 0 0 16px;
  border: 0;
  border-bottom: 1px solid var(--border-subtle);
  background: transparent;
}
.form-sec:last-of-type { padding-bottom: 0; border-bottom: 0; }
.fs-title { font-family: var(--font-mono); font-size: 9.5px; letter-spacing: 0.14em; text-transform: uppercase; color: var(--txt-3); }
.grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.select-field { display: flex; flex-direction: column; gap: 5px; }
.select-field > span { color: var(--txt-2); font-size: 11.5px; }
.select-field select { height: 32px; padding: 0 10px; border: 1px solid var(--line); border-radius: 9px; background: rgba(0, 0, 0, 0.24); color: var(--txt); font-size: 12px; }
.hint { color: var(--txt-3); font-size: 11px; line-height: 1.65; }
.err { padding: 8px 12px; border: 1px solid rgba(255, 122, 113, 0.25); border-radius: 9px; background: var(--sev-bg); color: var(--sev); font-size: 11.5px; }
.permission-tabs { display: flex; gap: 6px; flex-wrap: wrap; border-bottom: 1px solid var(--line); padding-bottom: 10px; }
.permission-tabs button { padding: 9px 12px; border: 0; border-radius: 8px; background: transparent; color: var(--txt-2); cursor: pointer; }
.permission-tabs button:hover { background: var(--raised); }
.permission-tabs button[aria-pressed=true] { background: var(--acc-12); color: var(--acc); font-weight: 600; }
.permission-tabs span { margin-left: 5px; font-variant-numeric: tabular-nums; }
.permission-help { font-size: 13px; color: var(--txt-2); line-height: 1.6; }
.resource-grid { display: grid; gap: 10px; grid-template-columns: repeat(auto-fit, minmax(min(240px, 100%), 1fr)); }
.resource-grid .check { border: 1px solid var(--line-hi); padding: 14px; overflow-wrap: anywhere; }
.resource-grid .check:has(:checked) { background: var(--acc-12); border-color: var(--acc); }
.perm { display: flex; flex-direction: column; gap: 12px; }
.perm-head { display: flex; align-items: flex-end; gap: 12px; }
.perm-head :deep(.ui-field) { flex: 1; }
.count { color: var(--txt-3); font-size: 11.5px; white-space: nowrap; }
.count b { color: var(--txt); font-family: var(--font-mono); font-weight: 500; }
.perm-tools { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; color: var(--txt-3); font-size: 11px; }
.perm-tools .muted { margin-right: auto; }
.switch { display: inline-flex; align-items: center; gap: 6px; cursor: pointer; }
.switch input { accent-color: var(--acc); }
.link { padding: 0; border: 0; background: none; color: var(--acc); font-size: 11.5px; cursor: pointer; }
.link:disabled { color: var(--txt-3); cursor: not-allowed; }
.link.danger { color: var(--sev); }
.groups { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; align-items: start; }
.group { border: 1px solid var(--line); border-radius: 11px; overflow: hidden; background: rgba(255, 255, 255, 0.022); }
.group > header { display: flex; align-items: center; gap: 8px; padding: 9px 12px; cursor: pointer; user-select: none; }
.group > header:hover { background: rgba(255, 255, 255, 0.045); }
.group > header strong { font-size: 12px; font-weight: 600; color: var(--txt); }
.gcount { color: var(--txt-3); font: 11px var(--font-mono); }
.group > header .link { margin-left: auto; }
.checks { display: flex; flex-direction: column; gap: 1px; padding: 6px; border-top: 1px solid var(--line); }
.check { display: flex; align-items: flex-start; gap: 8px; padding: 6px 8px; border-radius: 6px; cursor: pointer; font-size: 12px; }
.check:hover { background: var(--raised); }
.check input { margin-top: 2px; accent-color: var(--acc); flex: none; }
.check .text { min-width: 0; display: flex; flex-direction: column; gap: 2px; }
.check .name { color: var(--txt); font-size: 12.5px; line-height: 1.4; }
.check .desc { color: var(--txt-3); font-size: 11.5px; line-height: 1.5; }
.check .code { margin-left: auto; flex: none; padding: 1px 6px; border: 1px solid var(--line); border-radius: 999px; color: var(--txt-3); font: 10.5px var(--font-mono); }
.check.on { background: var(--acc-12); }
.check.on .name { color: var(--txt-strong); }
.check.diffAdd { box-shadow: inset 2px 0 0 var(--ok); }
.check.diffDel { box-shadow: inset 2px 0 0 var(--sev); opacity: .65; }
.diff { display: flex; flex-direction: column; gap: 8px; padding: 12px; border: 1px solid var(--line); border-radius: 10px; background: var(--panel-2); font-size: 12px; }
.diff > strong { font-weight: 500; }
.diff-row { display: flex; gap: 10px; align-items: flex-start; }
.add-label { flex: none; width: 64px; color: var(--ok); }
.del-label { flex: none; width: 64px; color: var(--sev); }
.chips { display: flex; flex-wrap: wrap; gap: 4px; }
.chip { padding: 1px 8px; border-radius: 999px; font-size: 11.5px; line-height: 1.7; }
.chip.add { background: rgba(76, 175, 125, .12); color: var(--ok); }
.chip.del { background: var(--sev-bg); color: var(--sev); }
.muted { color: var(--txt-3); }
@media (max-width: 980px) { .groups { grid-template-columns: 1fr; } }
</style>
