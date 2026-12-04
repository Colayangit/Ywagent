<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseInput from '@/components/ui/BaseInput.vue'
import BaseTable, { type TableColumn } from '@/components/ui/BaseTable.vue'
import StatusTag from '@/components/ui/StatusTag.vue'
import ErrorState from '@/components/ui/ErrorState.vue'
import {
  fetchMenuCatalog,
  fetchMenus,
  updateMenu,
  type AdminRow,
} from '@/api/endpoints'

const rows = ref<AdminRow[]>([])
const catalog = ref<AdminRow[]>([])
const loading = ref(false)
const error = ref('')
const notice = ref('')

const groupNames: Record<string, string> = {
  dialogue: '对话',
  runtime: '业务运行',
  system: '系统配置',
  general: '通用配置',
  business: '业务配置',
}

const columns: TableColumn[] = [
  { key: 'label', title: '菜单名称', width: '170px' },
  { key: 'groupCode', title: '分组', width: '110px' },
  { key: 'route', title: '路由', width: '230px', mono: true },
  { key: 'requiredPermission', title: '所需权限码', width: '180px', mono: true },
  { key: 'sortOrder', title: '排序', width: '70px', align: 'right' },
  { key: 'visible', title: '可见', width: '90px' },
  { key: 'actions', title: '操作', width: '100px' },
]

const message = (e: unknown, fallback: string) => (e instanceof Error ? e.message : fallback)
const sorted = computed(() =>
  [...rows.value].sort((a, b) => {
    const ga = String(a.groupCode)
    const gb = String(b.groupCode)
    if (ga !== gb) return ga.localeCompare(gb)
    return Number(a.sortOrder) - Number(b.sortOrder)
  }),
)

async function load(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    const [m, c] = await Promise.all([fetchMenus(), fetchMenuCatalog()])
    rows.value = m
    catalog.value = c
  } catch (e) {
    error.value = message(e, '菜单加载失败')
  } finally {
    loading.value = false
  }
}
onMounted(load)

const open = ref(false)
const saving = ref(false)
const editing = ref<AdminRow | null>(null)
const form = reactive({
  label: '',
  sortOrder: '100',
  requiredPermission: '',
  visible: true,
})

function beginEdit(row: AdminRow): void {
  editing.value = row
  Object.assign(form, {
    label: String(row.label ?? ''),
    sortOrder: String(row.sortOrder ?? 100),
    requiredPermission: String(row.requiredPermission ?? ''),
    visible: Boolean(row.visible),
  })
  notice.value = ''
  open.value = true
}

async function save(): Promise<void> {
  if (!editing.value) return
  saving.value = true
  try {
    await updateMenu(Number(editing.value.menuId), {
      label: form.label.trim(),
      sortOrder: Number(form.sortOrder) || 0,
      requiredPermission: form.requiredPermission || null,
      visible: form.visible,
      expectedRevision: Number(editing.value.revision ?? 1),
      touchPermission: true,
    })
    notice.value = '菜单已更新，刷新页面后侧边栏生效'
    open.value = false
    await load()
  } catch (e) {
    notice.value = message(e, '保存失败')
  } finally {
    saving.value = false
  }
}

async function toggleVisible(row: AdminRow): Promise<void> {
  try {
    await updateMenu(Number(row.menuId), {
      visible: !row.visible,
      expectedRevision: Number(row.revision ?? 1),
    })
    notice.value = `「${row.label}」已${row.visible ? '隐藏' : '显示'}`
    await load()
  } catch (e) {
    notice.value = message(e, '切换失败')
  }
}
</script>

<template>
  <div class="page">
    <header class="head">
      <div>
        <p class="kicker">系统配置 · 2-5</p>
        <h1>菜单管理</h1>
        <p>菜单来自代码注册；此处调整显示顺序、可见性与进入所需权限码</p>
      </div>
      <BaseButton @click="load">刷新</BaseButton>
    </header>

    <section class="note">
      <strong>为什么不能新增菜单？</strong>
      <p>菜单必须对应真实存在的路由与页面。新增页面需在前端注册路由后同步登记后端 <code>MENU_REGISTRY</code>，避免管理端造出不可达入口。</p>
      <span v-if="notice" class="notice">{{ notice }}</span>
    </section>

    <ErrorState v-if="error" :text="error" @retry="load" />
    <BaseTable v-else :columns="columns" :rows="sorted" :loading="loading" row-key="menuId">
      <template #cell-groupCode="{ value }">{{ groupNames[String(value)] ?? value }}</template>
      <template #cell-visible="{ value }">
        <StatusTag :tone="value ? 'ok' : 'neutral'" :text="value ? '可见' : '隐藏'" />
      </template>
      <template #cell-requiredPermission="{ value }">
        <code v-if="value">{{ value }}</code><span v-else class="muted">登录即可见</span>
      </template>
      <template #cell-actions="{ row }">
        <span class="ops">
          <BaseButton @click.stop="beginEdit(row as AdminRow)">编辑</BaseButton>
          <BaseButton @click.stop="toggleVisible(row as AdminRow)">{{ (row as AdminRow).visible ? '隐藏' : '显示' }}</BaseButton>
        </span>
      </template>
    </BaseTable>

    <BaseDrawer v-model:open="open" :title="`编辑菜单 · ${editing?.label ?? ''}`" :width="560">
      <div class="form">
        <BaseInput v-model="form.label" label="菜单名称" />
        <BaseInput v-model="form.sortOrder" label="排序（数字越小越靠前）" />
        <label class="select-field">
          <span>所需权限码</span>
          <select v-model="form.requiredPermission">
            <option value="">登录即可见</option>
            <option v-for="p in catalog" :key="String(p.code)" :value="String(p.code)">
              {{ p.code }} · {{ p.name }}
            </option>
          </select>
        </label>
        <label class="check">
          <input v-model="form.visible" type="checkbox" />
          <span>在侧边栏显示</span>
        </label>
        <p class="hint">路由与图标由代码注册，不能在此修改。用户权限变化后刷新页面即可看到最新导航。</p>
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
.note { display: flex; align-items: baseline; gap: 12px; margin: 20px 0 16px; padding: 12px 14px; border: 1px solid var(--line); border-radius: 10px; background: var(--panel); font-size: 12px; flex-wrap: wrap; }
.note strong { font-weight: 500; }
.note p { color: var(--txt-2); flex: 1; min-width: 260px; line-height: 1.6; }
.note code { font: 11.5px var(--font-mono); color: var(--acc); }
.notice { color: var(--warn); }
.muted { color: var(--txt-3); font-size: 12px; }
.ops { display: inline-flex; gap: 6px; }
.form { display: flex; flex-direction: column; gap: 16px; }
.select-field { display: flex; flex-direction: column; gap: 4px; }
.select-field > span { color: var(--txt-2); font-size: 12px; }
.select-field select { height: 30px; padding: 0 8px; border: 1px solid var(--line); border-radius: 6px; background: var(--panel-2); color: var(--txt); font-size: 12.5px; }
.check { display: flex; align-items: center; gap: 8px; font-size: 12.5px; }
.check input { accent-color: var(--acc); }
.hint { color: var(--txt-3); font-size: 12px; line-height: 1.6; }
</style>
