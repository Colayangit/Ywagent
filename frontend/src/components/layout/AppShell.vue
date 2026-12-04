<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AppIcon from '@/components/icons/AppIcon.vue'
import { fetchMenuNav } from '@/api/endpoints'
import { useAuthStore } from '@/stores/auth'
import { useSessionStore } from '@/stores/session'

type NavItem = { label: string; to: string; icon: string; routes?: string[] }
const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const session = useSessionStore()
const compact = ref(false)

const dialogue: NavItem[] = [
  { label: '历史对话', to: '/conversations', icon: 'history', routes: ['conversations'] },
]
/** 业务运行：事件 / 工单 / 任务（M1 主链路入口） */
const operations: NavItem[] = [
  { label: '事件中心', to: '/incidents', icon: 'alert', routes: ['incident-list', 'incident-detail'] },
  { label: '工单列表', to: '/tickets', icon: 'send', routes: ['tickets'] },
  { label: '任务中心', to: '/jobs', icon: 'git', routes: ['jobs'] },
]
const systemConfig: NavItem[] = [
  { label: '用户管理', to: '/system-admin/users', icon: 'users', routes: ['system-admin-users'] },
  { label: '组织管理', to: '/system-admin/organizations', icon: 'node', routes: ['system-admin-organizations'] },
  { label: '角色与权限', to: '/system-admin/roles', icon: 'key', routes: ['system-admin-roles'] },
  { label: '操作日志', to: '/system-admin/audit-logs', icon: 'history', routes: ['system-admin-audit-logs'] },
  { label: '菜单管理', to: '/system-admin/menus', icon: 'table', routes: ['system-admin-menus'] },
]
const generalConfig: NavItem[] = [
  { label: '数据库管理', to: '/datasources', icon: 'server', routes: ['datasources'] },
  { label: 'SQL 模板', to: '/sql-templates', icon: 'table', routes: ['sql-templates'] },
  { label: '探针管理', to: '/probes', icon: 'probe', routes: ['probes'] },
  { label: '资产管理', to: '/assets', icon: 'node', routes: ['assets'] },
  { label: '图谱管理', to: '/graph-config', icon: 'topo', routes: ['graph-config'] },
  { label: '容器管理', to: '/containers', icon: 'box', routes: ['containers'] },
  { label: '知识库配置', to: '/knowledge', icon: 'doc', routes: ['knowledge'] },
  { label: '模型配置', to: '/models', icon: 'brain', routes: ['models'] },
  { label: '风险预测', to: '/risk', icon: 'alert', routes: ['risk'] },
  { label: '对话管理', to: '/conversation-config', icon: 'users', routes: ['conversation-config'] },
  { label: '接口管理', to: '/interfaces', icon: 'key', routes: ['interfaces'] },
]
const businessConfig: NavItem[] = [
  { label: '规则构建', to: '/rules', icon: 'git', routes: ['rules'] },
  { label: '图谱构建', to: '/topology', icon: 'topo', routes: ['topology'] },
  { label: '知识集构建', to: '/knowledge-sets', icon: 'doc', routes: ['knowledge-sets'] },
  { label: '服务授权', to: '/service-authorization', icon: 'key', routes: ['service-authorization'] },
  { label: '智能体发布', to: '/assistant-config', icon: 'send', routes: ['assistant-config'] },
]
const allItems = [
  { label: '新建对话', to: '/', icon: 'plus', routes: ['chat'] },
  { label: '配置中心', to: '/system', icon: 'dashboard', routes: ['system-overview'] },
  ...dialogue, ...operations, ...systemConfig, ...generalConfig, ...businessConfig,
]

const routeName = computed(() => String(route.name ?? ''))
const pageTitle = computed(() => allItems.find((item) => item.routes?.includes(routeName.value))?.label ?? '智能运维助手')
const statusText = computed(() => ({ idle: '空闲', running: '分析中', completed: '已完成', failed: '失败', canceled: '已取消' }[session.runStatus]))
const isActive = (item: NavItem) => item.routes?.includes(routeName.value) ?? false

/* 菜单可见性由后端 /menus/nav 按权限码下发；接口失败时回退为全量静态导航。 */
const allowedRoutes = ref<Set<string> | null>(null)
function visible(items: NavItem[]): NavItem[] {
  if (!allowedRoutes.value) return items
  const allow = allowedRoutes.value
  return items.filter((item) => allow.has(item.to))
}
const visibleDialogue = computed(() => visible(dialogue))
const visibleOperations = computed(() => visible(operations))
const visibleSystemConfig = computed(() => visible(systemConfig))
const visibleGeneralConfig = computed(() => visible(generalConfig))
const visibleBusinessConfig = computed(() => visible(businessConfig))

async function logout(): Promise<void> {
  await auth.logout()
  await router.push('/login')
}
async function newConversation(): Promise<void> {
  session.reset()
  await router.push('/')
}
onMounted(() => {
  if (!auth.me) void auth.fetchMe()
  void fetchMenuNav()
    .then((rows) => {
      allowedRoutes.value = new Set(rows.map((r) => String(r.route)))
    })
    .catch(() => {
      allowedRoutes.value = null
    })
})
</script>

<template>
  <div class="app-frame" :class="{ compact }">
    <aside class="sidebar">
      <div class="brand">
        <span class="brand-mark"><span class="live-dot" /></span>
        <div v-if="!compact" class="brand-copy"><strong>智能运维助手</strong><span>Operations console</span></div>
      </div>
      <nav class="navigation" aria-label="主导航">
        <section class="nav-group">
          <button class="new-chat" :class="{ active: routeName === 'chat' }" type="button" title="新建对话" @click="newConversation">
            <span class="nav-icon"><AppIcon name="plus" :size="17" /></span><span v-if="!compact">新建对话</span>
          </button>
          <router-link v-for="item in visibleDialogue" :key="item.to" :to="item.to" class="nav-item" :class="{ active: isActive(item) }" :title="item.label">
            <span class="nav-icon"><AppIcon :name="item.icon" :size="17" /></span><span v-if="!compact">{{ item.label }}</span>
          </router-link>
        </section>
        <section class="nav-group nav-subgroup">
          <p v-if="!compact" class="nav-label">业务运行</p>
          <router-link v-for="item in visibleOperations" :key="item.to" :to="item.to" class="nav-item" :class="{ active: isActive(item) }" :title="item.label">
            <span class="nav-icon"><AppIcon :name="item.icon" :size="17" /></span><span v-if="!compact">{{ item.label }}</span>
          </router-link>
        </section>
        <section class="nav-group">
          <p v-if="!compact" class="nav-label">配置中心</p>
          <router-link to="/system" class="nav-item" :class="{ active: routeName === 'system-overview' }" title="配置总览"><span class="nav-icon"><AppIcon name="dashboard" :size="17" /></span><span v-if="!compact">配置总览</span></router-link>
        </section>
        <section class="nav-group nav-subgroup">
          <p v-if="!compact" class="nav-label">系统配置</p>
          <router-link v-for="item in visibleSystemConfig" :key="item.to" :to="item.to" class="nav-item" :class="{ active: isActive(item) }" :title="item.label">
            <span class="nav-icon"><AppIcon :name="item.icon" :size="17" /></span><span v-if="!compact">{{ item.label }}</span>
          </router-link>
        </section>
        <section class="nav-group nav-subgroup">
          <p v-if="!compact" class="nav-label">通用配置</p>
          <router-link v-for="item in visibleGeneralConfig" :key="item.to" :to="item.to" class="nav-item" :class="{ active: isActive(item) }" :title="item.label">
            <span class="nav-icon"><AppIcon :name="item.icon" :size="17" /></span><span v-if="!compact">{{ item.label }}</span>
          </router-link>
        </section>
        <section class="nav-group nav-subgroup">
          <p v-if="!compact" class="nav-label">业务配置</p>
          <router-link v-for="item in visibleBusinessConfig" :key="item.to" :to="item.to" class="nav-item" :class="{ active: isActive(item) }" :title="item.label">
            <span class="nav-icon"><AppIcon :name="item.icon" :size="17" /></span><span v-if="!compact">{{ item.label }}</span>
          </router-link>
        </section>
      </nav>
      <div class="sidebar-foot"><button class="collapse" type="button" @click="compact = !compact"><AppIcon :name="compact ? 'chevronRight' : 'chevronLeft'" :size="16" /><span v-if="!compact">收起导航</span></button></div>
    </aside>
    <section class="workspace-shell">
      <header class="topbar">
        <div class="page-context"><span class="eyebrow">Ywagent</span><strong>{{ pageTitle }}</strong></div>
        <div class="top-actions">
          <div class="runtime-status" :class="`is-${session.runStatus}`"><span class="status-dot" /><span>{{ statusText }}</span><span v-if="session.runId" class="mono">{{ session.runId.slice(0, 10) }}</span></div>
          <div class="environment"><AppIcon name="server" :size="15" />生产环境</div>
          <div class="account"><span class="avatar">{{ (auth.me?.displayName || auth.me?.username || '管').slice(0, 1) }}</span><span class="account-name">{{ auth.me?.displayName || auth.me?.username || '管理员' }}</span></div>
          <button class="icon-button" type="button" title="退出登录" @click="logout"><AppIcon name="logout" :size="16" /></button>
        </div>
      </header>
      <main class="main-content"><slot /></main>
    </section>
  </div>
</template>

<style scoped>
.app-frame{height:100vh;display:flex;overflow:hidden;background:var(--bg)}.sidebar{width:264px;flex:none;display:flex;flex-direction:column;background:var(--sidebar);border-right:1px solid var(--line);transition:width 180ms var(--ease)}.compact .sidebar{width:72px}.brand{height:64px;display:flex;align-items:center;gap:12px;padding:0 20px;border-bottom:1px solid var(--line)}.compact .brand{padding:0;justify-content:center}.brand-mark{width:32px;height:32px;display:grid;place-items:center;border-radius:9px;background:var(--raised);border:1px solid var(--line-hi)}.live-dot{width:10px;height:10px;border-radius:50%;background:var(--ok);box-shadow:0 0 0 4px var(--ok-bg)}.brand-copy{min-width:0;display:flex;flex-direction:column;line-height:1.2}.brand-copy strong{font-size:15px;font-weight:600;color:var(--txt);white-space:nowrap}.brand-copy span{margin-top:4px;color:var(--txt-3);font:11px/1 var(--font-mono)}.navigation{flex:1;overflow-y:auto;padding:16px 12px}.compact .navigation{padding:16px 10px}.nav-group+.nav-group{margin-top:24px}.nav-subgroup+.nav-subgroup{margin-top:20px}.nav-label{padding:0 10px;margin-bottom:8px;font-size:12px;color:var(--txt-3)}.nav-item,.new-chat{width:100%;height:36px;display:flex;align-items:center;gap:10px;padding:0 10px;margin:2px 0;border:0;border-radius:8px;background:transparent;color:var(--txt-2);text-decoration:none;font:13px var(--font-ui);cursor:pointer;transition:background-color 120ms var(--ease),color 120ms var(--ease)}.new-chat{margin-bottom:4px;background:var(--acc);color:#0d1620}.new-chat .nav-icon{color:#0d1620}.new-chat:hover{filter:brightness(1.06)}.compact .nav-item,.compact .new-chat{width:44px;justify-content:center;padding:0}.nav-item:hover{color:var(--txt);background:var(--raised)}.nav-item.active{color:var(--txt);background:var(--active);box-shadow:inset 2px 0 0 var(--acc)}.nav-icon{width:20px;display:grid;place-items:center;color:var(--txt-3)}.nav-item.active .nav-icon{color:var(--acc)}.sidebar-foot{padding:12px;border-top:1px solid var(--line)}.collapse{width:100%;height:36px;display:flex;align-items:center;justify-content:center;gap:8px;border:0;border-radius:8px;background:transparent;color:var(--txt-3);cursor:pointer}.collapse:hover{color:var(--txt);background:var(--raised)}.workspace-shell{flex:1;min-width:0;display:flex;flex-direction:column}.topbar{height:64px;flex:none;display:flex;align-items:center;justify-content:space-between;gap:24px;padding:0 28px;background:var(--panel);border-bottom:1px solid var(--line)}.page-context{display:flex;align-items:baseline;gap:10px}.page-context strong{font-size:15px;font-weight:500}.eyebrow{color:var(--txt-3);font:11px/1 var(--font-mono)}.top-actions{display:flex;align-items:center;gap:12px;color:var(--txt-2);font-size:12px}.runtime-status,.environment,.account{height:32px;display:flex;align-items:center;gap:8px;padding:0 10px;border:1px solid var(--line);border-radius:8px;background:var(--bg)}.status-dot{width:7px;height:7px;border-radius:50%;background:var(--na)}.runtime-status.is-running .status-dot{background:var(--warn)}.runtime-status.is-completed .status-dot{background:var(--ok)}.runtime-status.is-failed .status-dot,.runtime-status.is-canceled .status-dot{background:var(--sev)}.avatar{width:22px;height:22px;display:grid;place-items:center;border-radius:7px;background:var(--raised);color:var(--txt);font-size:11px}.icon-button{width:32px;height:32px;display:grid;place-items:center;border:1px solid var(--line);border-radius:8px;background:var(--bg);color:var(--txt-3);cursor:pointer}.icon-button:hover{color:var(--txt);border-color:var(--line-hi)}.main-content{flex:1;min-width:0;min-height:0;overflow:auto;display:flex;flex-direction:column}@media(max-width:960px){.sidebar{width:72px}.brand-copy,.nav-label,.nav-item>span:not(.nav-icon),.new-chat>span:not(.nav-icon),.collapse span,.environment,.account-name{display:none}.brand{padding:0;justify-content:center}.navigation{padding:16px 10px}.nav-item,.new-chat{width:44px;justify-content:center;padding:0}.topbar{padding:0 16px}}
</style>
