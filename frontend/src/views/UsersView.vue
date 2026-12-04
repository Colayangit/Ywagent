<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseInput from '@/components/ui/BaseInput.vue'
import BaseTable, { type TableColumn } from '@/components/ui/BaseTable.vue'
import StatusTag from '@/components/ui/StatusTag.vue'
import ErrorState from '@/components/ui/ErrorState.vue'
import { labelOf, USER_STATUS_LABELS } from '@/utils/labels'
import {
  createUser,
  fetchOrgs,
  fetchRoles,
  fetchUsers,
  setUserRoles,
  updateUser,
  type AdminRow,
} from '@/api/endpoints'

const rows = ref<AdminRow[]>([])
const orgs = ref<AdminRow[]>([])
const roles = ref<AdminRow[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const keyword = ref('')
const statusFilter = ref('')
const loading = ref(false)
const error = ref('')
const notice = ref('')

const columns: TableColumn[] = [
  { key: 'username', title: '用户名', width: '160px', mono: true },
  { key: 'displayName', title: '显示名', width: '150px' },
  { key: 'orgName', title: '组织', width: '160px' },
  { key: 'roles', title: '角色' },
  { key: 'status', title: '状态', width: '96px' },
  { key: 'lastLoginAt', title: '最近登录', width: '170px', mono: true },
  { key: 'actions', title: '操作', width: '90px' },
]

const message = (e: unknown, fallback: string) => (e instanceof Error ? e.message : fallback)
const fmt = (value: unknown) =>
  typeof value === 'string' && value ? value.replace('T', ' ').slice(0, 19) : '—'
const statusTone = (status: unknown) =>
  status === 'ACTIVE' ? 'ok' : status === 'LOCKED' ? 'warning' : 'neutral'

async function load(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    const res = await fetchUsers({
      keyword: keyword.value.trim() || undefined,
      status: statusFilter.value || undefined,
      page: page.value,
      pageSize,
    })
    rows.value = res.items
    total.value = res.total
  } catch (e) {
    error.value = message(e, '用户列表加载失败')
  } finally {
    loading.value = false
  }
}

async function loadRefs(): Promise<void> {
  try {
    const [o, r] = await Promise.all([fetchOrgs(), fetchRoles()])
    orgs.value = o
    roles.value = r
  } catch {
    /* 参考数据失败不阻塞列表 */
  }
}

onMounted(() => {
  void load()
  void loadRefs()
})

const pages = computed(() => Math.max(1, Math.ceil(total.value / pageSize)))
function goto(next: number): void {
  page.value = Math.min(Math.max(1, next), pages.value)
  void load()
}
function search(): void {
  page.value = 1
  void load()
}

/* ---------- 新建 / 编辑 ---------- */
const open = ref(false)
const saving = ref(false)
const editing = ref<AdminRow | null>(null)
const form = reactive({
  username: '',
  displayName: '',
  orgId: '',
  status: 'ACTIVE',
  password: '',
  confirm: '',
  roleIds: [] as number[],
})

const orgOptions = computed(() => orgs.value)
const activeRoles = computed(() => roles.value.filter((r) => r.status !== 'DISABLED'))

function beginCreate(): void {
  editing.value = null
  Object.assign(form, {
    username: '', displayName: '', orgId: '', status: 'ACTIVE',
    password: '', confirm: '', roleIds: [],
  })
  notice.value = ''
  open.value = true
}

function beginEdit(row: AdminRow): void {
  editing.value = row
  const ids = roles.value
    .filter((r) => Array.isArray(row.roles) && (row.roles as string[]).includes(String(r.code)))
    .map((r) => Number(r.roleId))
  Object.assign(form, {
    username: String(row.username ?? ''),
    displayName: String(row.displayName ?? ''),
    orgId: row.orgId == null ? '' : String(row.orgId),
    status: String(row.status ?? 'ACTIVE'),
    password: '',
    confirm: '',
    roleIds: ids,
  })
  notice.value = ''
  open.value = true
}

function toggleRole(id: number): void {
  const i = form.roleIds.indexOf(id)
  if (i >= 0) form.roleIds.splice(i, 1)
  else form.roleIds.push(id)
}

async function save(): Promise<void> {
  const isCreate = !editing.value
  if (isCreate && form.username.trim().length < 3) {
    notice.value = '用户名至少 3 个字符'
    return
  }
  if ((isCreate || form.password) && form.password.length < 8) {
    notice.value = '口令至少 8 个字符'
    return
  }
  if (form.password && form.password !== form.confirm) {
    notice.value = '两次输入的口令不一致'
    return
  }
  saving.value = true
  try {
    if (isCreate) {
      await createUser({
        username: form.username.trim(),
        password: form.password,
        displayName: form.displayName.trim() || form.username.trim(),
        orgId: form.orgId ? Number(form.orgId) : null,
        roleIds: form.roleIds,
        status: form.status,
      })
    } else {
      const id = Number(editing.value?.userId)
      const originalOrg = editing.value?.orgId == null ? '' : String(editing.value.orgId)
      await updateUser(id, {
        displayName: form.displayName.trim(),
        status: form.status,
        password: form.password || undefined,
        orgId: form.orgId ? Number(form.orgId) : null,
        changeOrg: form.orgId !== originalOrg,
      })
      await setUserRoles(id, form.roleIds)
    }
    notice.value = isCreate ? '用户已创建' : '已保存'
    open.value = false
    await load()
  } catch (e) {
    notice.value = message(e, '保存失败')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <div class="page">
    <header class="head">
      <div>
        <p class="kicker">系统配置 · 2-1</p>
        <h1>用户管理</h1>
        <p>维护平台账号、组织归属、角色和登录状态；口令只写入不回显</p>
      </div>
      <BaseButton type="primary" @click="beginCreate">新建用户</BaseButton>
    </header>

    <section class="toolbar">
      <BaseInput v-model="keyword" label="搜索" placeholder="用户名或显示名" @keyup.enter="search" />
      <label class="select-field">
        <span>状态</span>
        <select v-model="statusFilter" @change="search">
          <option value="">全部</option>
          <option value="ACTIVE">启用</option>
          <option value="LOCKED">锁定</option>
          <option value="DISABLED">停用</option>
        </select>
      </label>
      <BaseButton @click="search">查询</BaseButton>
      <BaseButton @click="load">刷新</BaseButton>
      <span class="total">共 {{ total }} 人</span>
    </section>

    <ErrorState v-if="error" :text="error" @retry="load" />
    <BaseTable v-else :columns="columns" :rows="rows" :loading="loading" row-key="userId">
      <template #cell-roles="{ value }">
        <span v-if="Array.isArray(value) && value.length" class="chips">
          <code v-for="code in value" :key="String(code)" class="chip">{{ code }}</code>
        </span>
        <span v-else class="muted">未分配</span>
      </template>
      <template #cell-status="{ value }">
        <StatusTag :tone="statusTone(value)" :text="labelOf(USER_STATUS_LABELS, value)" />
      </template>
      <template #cell-lastLoginAt="{ value }"><span class="mono">{{ fmt(value) }}</span></template>
      <template #cell-actions="{ row }">
        <BaseButton @click.stop="beginEdit(row as AdminRow)">编辑</BaseButton>
      </template>
    </BaseTable>

    <div v-if="pages > 1" class="pager">
      <BaseButton :disabled="page <= 1" @click="goto(page - 1)">上一页</BaseButton>
      <span>{{ page }} / {{ pages }}</span>
      <BaseButton :disabled="page >= pages" @click="goto(page + 1)">下一页</BaseButton>
    </div>

    <BaseDrawer v-model:open="open" :title="editing ? '编辑用户' : '新建用户'" :width="620">
      <div class="form">
        <BaseInput
          v-model="form.username"
          label="用户名"
          placeholder="登录账号，至少 3 位"
          :disabled="!!editing"
        />
        <BaseInput v-model="form.displayName" label="显示名" placeholder="如：张运维" />
        <label class="select-field">
          <span>所属组织</span>
          <select v-model="form.orgId">
            <option value="">不归属组织</option>
            <option v-for="o in orgOptions" :key="String(o.orgId)" :value="String(o.orgId)">
              {{ '　'.repeat(Math.max(0, Number(o.orgLevel) - 1)) }}{{ o.name }}
            </option>
          </select>
        </label>
        <label class="select-field">
          <span>账号状态</span>
          <select v-model="form.status">
            <option value="ACTIVE">启用</option>
            <option value="LOCKED">锁定</option>
            <option value="DISABLED">停用</option>
          </select>
        </label>

        <div class="roles">
          <span class="label">角色</span>
          <div class="chips">
            <button
              v-for="r in activeRoles"
              :key="String(r.roleId)"
              type="button"
              :class="['chip', 'clickable', { on: form.roleIds.includes(Number(r.roleId)) }]"
              @click="toggleRole(Number(r.roleId))"
            >{{ r.name }} <small>{{ r.code }}</small></button>
            <span v-if="!activeRoles.length" class="muted">暂无可用角色</span>
          </div>
        </div>

        <BaseInput
          v-model="form.password"
          type="password"
          :label="editing ? '重置口令（留空不修改）' : '初始口令'"
          placeholder="至少 8 位"
          autocomplete="new-password"
        />
        <BaseInput
          v-if="form.password"
          v-model="form.confirm"
          type="password"
          label="确认口令"
          autocomplete="new-password"
        />
        <p class="hint">修改组织会递增该用户的权限版本，使其旧令牌立即失效并按新组织重算权限。</p>
        <p v-if="notice" class="notice">{{ notice }}</p>
      </div>
      <template #footer>
        <BaseButton @click="open = false">取消</BaseButton>
        <BaseButton type="primary" :loading="saving" @click="save">保存</BaseButton>
      </template>
    </BaseDrawer>
  </div>
</template>

<style scoped>
.page { width: 100%; padding: 28px 32px 32px; }
.head { display: flex; align-items: flex-end; justify-content: space-between; }
.kicker { margin-bottom: 8px; color: var(--acc); font: 12px/1 var(--font-mono); }
h1 { font-size: 28px; font-weight: 500; }
.head p:last-child { margin-top: 8px; color: var(--txt-2); font-size: 13px; }
.toolbar { display: flex; align-items: flex-end; gap: 12px; margin: 22px 0 16px; flex-wrap: wrap; }
.toolbar :deep(.ui-field) { width: 240px; }
.total { margin-left: auto; color: var(--txt-3); font-size: 12px; }
.select-field { display: flex; flex-direction: column; gap: 4px; }
.select-field > span { color: var(--txt-2); font-size: 12px; }
.select-field select { height: 30px; min-width: 140px; padding: 0 8px; border: 1px solid var(--line); border-radius: 6px; background: var(--panel-2); color: var(--txt); font-size: 12.5px; }
.chips { display: inline-flex; gap: 6px; flex-wrap: wrap; }
.chip { padding: 2px 7px; border: 1px solid var(--line); border-radius: 999px; background: var(--panel-2); color: var(--txt-2); font: 11px var(--font-mono); }
.chip.clickable { cursor: pointer; font-family: var(--font-ui); font-size: 12px; padding: 4px 10px; }
.chip.on { border-color: rgba(102, 163, 255, .55); background: var(--acc-12); color: var(--acc); }
.chip small { color: var(--txt-3); font-size: 10px; margin-left: 4px; }
.mono { font-family: var(--font-mono); font-size: 11.5px; color: var(--txt-2); }
.muted { color: var(--txt-3); font-size: 12px; }
.pager { display: flex; align-items: center; justify-content: center; gap: 14px; margin-top: 16px; color: var(--txt-2); font-size: 12px; }
.form { display: flex; flex-direction: column; gap: 16px; }
.roles { display: flex; flex-direction: column; gap: 8px; }
.label { color: var(--txt-2); font-size: 12px; }
.hint { color: var(--txt-3); font-size: 12px; line-height: 1.6; }
.notice { color: var(--warn); font-size: 12px; }
</style>
