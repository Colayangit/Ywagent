<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import ListPageTemplate from '@/views/templates/ListPageTemplate.vue'
import BaseTable, { type TableColumn } from '@/components/ui/BaseTable.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseInput from '@/components/ui/BaseInput.vue'
import StatusTag from '@/components/ui/StatusTag.vue'
import ErrorState from '@/components/ui/ErrorState.vue'
import { PROBE_STATUS_LABELS, labelOf } from '@/utils/labels'
import {
  createProbe,
  fetchProbes,
  refreshProbeToken,
  revokeProbe,
  upgradeProbe,
  type AdminRow,
} from '@/api/endpoints'

const rows = ref<AdminRow[]>([])
const total = ref(0)
const page = ref(1)
const loading = ref(false)
const error = ref('')
const notice = ref('')
const columns: TableColumn[] = [
  { key: 'name', title: '探针名称', width: '180px' },
  { key: 'hostIp', title: '服务器 IP', width: '140px', mono: true },
  { key: 'status', title: '状态', width: '110px' },
  { key: 'agentVersion', title: '版本', width: '100px', mono: true },
  { key: 'lastHeartbeatAt', title: '最近心跳', width: '180px', mono: true },
  { key: 'reportPeriodS', title: '上报周期', width: '90px', mono: true },
  { key: 'actions', title: '操作', width: '260px' },
]
const value = (row: AdminRow, key: string) => row[key]
const idOf = (row: AdminRow) => Number(row.probeId ?? row.probe_id ?? row.id)
const fmt = (v: unknown) => (typeof v === 'string' && v ? v.replace('T', ' ').slice(0, 19) : '—')
const tone = (s: unknown): 'ok' | 'warning' | 'critical' | 'neutral' =>
  s === 'ACTIVE' ? 'ok'
    : s === 'UPGRADING' || s === 'PENDING_REGISTER' ? 'warning'
      : s === 'OFFLINE' || s === 'REVOKED' ? 'critical' : 'neutral'
const message = (e: unknown, fallback: string) => (e instanceof Error ? e.message : fallback)

async function load(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    const r = await fetchProbes(page.value, 50)
    rows.value = r.items
    total.value = r.total
  } catch (e) {
    error.value = message(e, '探针加载失败')
  } finally {
    loading.value = false
  }
}
onMounted(load)

/* ---------- 登记 / 重签：一次性注册凭据 ---------- */
const createOpen = ref(false)
const saving = ref(false)
const result = ref<AdminRow | null>(null)
const tokenVisible = ref(false)
const copied = ref('')
const form = reactive({
  name: '',
  hostIp: '',
  arch: 'x86_64',
  reportPeriodS: '60',
  installDir: '/opt/ywagent-probe',
  collectDir: '/var/log',
})

function resetForm(): void {
  Object.assign(form, {
    name: '', hostIp: '', arch: 'x86_64', reportPeriodS: '60',
    installDir: '/opt/ywagent-probe', collectDir: '/var/log',
  })
  result.value = null
  tokenVisible.value = false
  copied.value = ''
}

function showResult(payload: AdminRow): void {
  result.value = payload
  tokenVisible.value = false
  copied.value = ''
  createOpen.value = true
}

async function save(): Promise<void> {
  if (!form.name.trim()) {
    notice.value = '请填写探针名称'
    return
  }
  saving.value = true
  result.value = null
  try {
    showResult(await createProbe({
      name: form.name.trim(),
      hostIp: form.hostIp || null,
      arch: form.arch || null,
      reportPeriodS: Number(form.reportPeriodS) || 60,
      installDir: form.installDir || null,
      collectDir: form.collectDir || null,
    }))
    notice.value = '探针已登记，请立即保存一次性注册凭据'
    await load()
  } catch (e) {
    notice.value = message(e, '登记失败')
  } finally {
    saving.value = false
  }
}

async function renew(row: AdminRow): Promise<void> {
  try {
    showResult(await refreshProbeToken(idOf(row)))
    notice.value = '注册凭证已重新签发（旧凭证已作废）'
  } catch (e) {
    notice.value = message(e, '签发失败')
  }
}

async function copy(label: string, text: unknown): Promise<void> {
  const raw = String(text ?? '')
  if (!raw) return
  try {
    await navigator.clipboard.writeText(raw)
    copied.value = label
    window.setTimeout(() => { if (copied.value === label) copied.value = '' }, 1600)
  } catch {
    notice.value = '浏览器不允许自动复制，请手动选中文本'
  }
}

const token = () => String(result.value?.registerToken ?? result.value?.register_token ?? '')
const maskedToken = () => (token() ? `${token().slice(0, 6)}••••••${token().slice(-4)}` : '—')

async function revoke(row: AdminRow): Promise<void> {
  if (!window.confirm(`确认吊销探针「${String(value(row, 'name') ?? '')}」？`)) return
  try {
    await revokeProbe(idOf(row))
    notice.value = '探针已吊销'
    await load()
  } catch (e) {
    notice.value = message(e, '吊销失败')
  }
}

/* ---------- 升级 / 回滚 ---------- */
const upgradeOpen = ref(false)
const upgrading = ref(false)
const upgradeTarget = ref<AdminRow | null>(null)
const upgradeForm = reactive({
  action: 'UPGRADE' as 'UPGRADE' | 'ROLLBACK',
  toVersion: '',
  artifactUrl: '',
  sha256: '',
})

function openUpgrade(row: AdminRow): void {
  upgradeTarget.value = row
  Object.assign(upgradeForm, { action: 'UPGRADE', toVersion: '', artifactUrl: '', sha256: '' })
  upgradeOpen.value = true
}

async function submitUpgrade(): Promise<void> {
  if (!upgradeTarget.value || !upgradeForm.toVersion.trim()) {
    notice.value = '请填写目标版本号'
    return
  }
  upgrading.value = true
  try {
    await upgradeProbe(idOf(upgradeTarget.value), {
      toVersion: upgradeForm.toVersion.trim(),
      action: upgradeForm.action,
      artifactUrl: upgradeForm.artifactUrl.trim() || null,
      sha256: upgradeForm.sha256.trim() || null,
    })
    notice.value = `${upgradeForm.action === 'ROLLBACK' ? '回滚' : '升级'}任务已下发`
    upgradeOpen.value = false
    await load()
  } catch (e) {
    notice.value = message(e, '下发失败')
  } finally {
    upgrading.value = false
  }
}
</script>

<template>
  <ListPageTemplate v-model:page="page" title="探针管理" :total="total" :page-size="50" :loading="loading" @update:page="load">
    <template #actions><BaseButton type="primary" @click="resetForm(); createOpen = true">登记探针</BaseButton></template>
    <template #filters><BaseButton @click="load">刷新</BaseButton><span class="caption">服务器登记、注册凭证、心跳状态和版本升级</span><span v-if="notice" class="notice">{{ notice }}</span></template>
    <ErrorState v-if="error" :text="error" @retry="load" />
    <BaseTable v-else :columns="columns" :rows="rows" row-key="probeId" :loading="loading">
      <template #cell-status="{ value: status }"><StatusTag :tone="tone(status)" :text="labelOf(PROBE_STATUS_LABELS, status ?? 'UNKNOWN')" /></template>
      <template #cell-lastHeartbeatAt="{ value: ts }"><span class="mono">{{ fmt(ts) }}</span></template>
      <template #cell-reportPeriodS="{ value: seconds }"><span>{{ seconds ?? '—' }}s</span></template>
      <template #cell-actions="{ row }">
        <div class="actions">
          <BaseButton @click="renew(row as AdminRow)">重签凭证</BaseButton>
          <BaseButton @click="openUpgrade(row as AdminRow)">升级</BaseButton>
          <BaseButton type="danger" @click="revoke(row as AdminRow)">吊销</BaseButton>
        </div>
      </template>
    </BaseTable>

    <BaseDrawer v-model:open="createOpen" title="登记探针" :width="600">
      <div class="form">
        <BaseInput v-model="form.name" label="探针名称" placeholder="如：华东生产节点 01" />
        <div class="grid">
          <BaseInput v-model="form.hostIp" label="服务器 IP" placeholder="192.168.1.10" />
          <BaseInput v-model="form.arch" label="架构" placeholder="x86_64 / aarch64" />
        </div>
        <div class="grid">
          <BaseInput v-model="form.installDir" label="安装目录" />
          <BaseInput v-model="form.collectDir" label="采集目录" />
        </div>
        <BaseInput v-model="form.reportPeriodS" label="上报周期（秒）" placeholder="60" />
        <p class="hint">登记后平台签发一次性注册凭据，需在探针首次注册时使用；关闭后无法再次查看。</p>

        <section v-if="result" class="secret">
          <header>
            <strong>一次性注册凭据</strong>
            <span class="badge">{{ labelOf(PROBE_STATUS_LABELS, result.status ?? 'PENDING_REGISTER') }}</span>
          </header>
          <p>该凭据仅在本次签发时返回。请复制到探针安装命令或部署系统，完成后关闭此窗口。</p>
          <dl>
            <dt>探针 ID</dt>
            <dd>
              <code>{{ result.probeId ?? result.probe_id }}</code>
              <button type="button" class="link" @click="copy('id', result.probeId ?? result.probe_id)">{{ copied === 'id' ? '已复制' : '复制' }}</button>
            </dd>
            <dt>注册令牌</dt>
            <dd class="token">
              <code>{{ tokenVisible ? token() : maskedToken() }}</code>
              <button type="button" class="link" @click="tokenVisible = !tokenVisible">{{ tokenVisible ? '隐藏' : '显示' }}</button>
              <button type="button" class="link" @click="copy('token', token())">{{ copied === 'token' ? '已复制' : '复制' }}</button>
            </dd>
            <dt>过期时间</dt>
            <dd><code>{{ fmt(result.expiresAt ?? result.expires_at) }}</code></dd>
          </dl>
        </section>
      </div>
      <template #footer>
        <BaseButton @click="createOpen = false">关闭</BaseButton>
        <BaseButton type="primary" :loading="saving" @click="save">登记并签发凭证</BaseButton>
      </template>
    </BaseDrawer>

    <BaseDrawer v-model:open="upgradeOpen" title="升级 / 回滚探针" :width="520">
      <div class="form">
        <p class="hint">目标探针：{{ String(upgradeTarget?.name ?? '—') }}（当前版本 {{ String(upgradeTarget?.agentVersion ?? upgradeTarget?.agent_version ?? '未知') }}）</p>
        <div class="mode">
          <button :class="{ active: upgradeForm.action === 'UPGRADE' }" @click="upgradeForm.action = 'UPGRADE'">升级</button>
          <button :class="{ active: upgradeForm.action === 'ROLLBACK' }" @click="upgradeForm.action = 'ROLLBACK'">回滚</button>
        </div>
        <BaseInput v-model="upgradeForm.toVersion" :label="upgradeForm.action === 'ROLLBACK' ? '回滚目标版本' : '目标版本'" placeholder="如：1.4.2" />
        <BaseInput v-model="upgradeForm.artifactUrl" label="制品地址（可选）" placeholder="https://.../ywprobe-1.4.2.tar.gz" />
        <BaseInput v-model="upgradeForm.sha256" label="SHA-256（可选）" placeholder="用于校验下载制品" />
        <p class="hint">平台只做编排与留痕，实际下载/替换由探针侧完成；ARM 环境暂不提供安装包。</p>
      </div>
      <template #footer>
        <BaseButton @click="upgradeOpen = false">取消</BaseButton>
        <BaseButton type="primary" :loading="upgrading" @click="submitUpgrade">确认下发</BaseButton>
      </template>
    </BaseDrawer>
  </ListPageTemplate>
</template>

<style scoped>
.caption, .notice { font-size: 12px; color: var(--txt-3); }
.notice { color: var(--ok); }
.actions { display: flex; gap: 8px; flex-wrap: wrap; }
.form { display: flex; flex-direction: column; gap: 16px; }
.grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.hint { color: var(--txt-3); font-size: 12px; line-height: 1.6; }
.mode { width: max-content; display: flex; gap: 2px; padding: 3px; border: 1px solid var(--line); border-radius: 9px; background: var(--sidebar); }
.mode button { height: 28px; padding: 0 14px; border: 0; border-radius: 6px; background: transparent; color: var(--txt-3); font-size: 12px; cursor: pointer; }
.mode button.active { background: var(--active); color: var(--txt); }
.secret { padding: 16px; border: 1px solid rgba(226, 163, 54, .3); border-radius: 12px; background: var(--warn-bg); }
.secret header { display: flex; align-items: center; justify-content: space-between; }
.secret strong { font-weight: 500; }
.secret p { margin: 4px 0 12px; color: var(--txt-2); font-size: 12px; line-height: 1.6; }
.secret dl { display: grid; grid-template-columns: 84px minmax(0, 1fr); gap: 10px 12px; font-size: 12.5px; }
.secret dt { color: var(--txt-3); }
.secret dd { display: flex; align-items: center; gap: 8px; min-width: 0; flex-wrap: wrap; }
.secret code { overflow-wrap: anywhere; font: 12px/1.5 var(--font-mono); }
.badge { padding: 2px 8px; border: 1px solid var(--line-hi); border-radius: 999px; color: var(--txt-2); font-size: 11px; }
.link { padding: 0; border: 0; background: none; color: var(--acc); font-size: 12px; cursor: pointer; }
@media (max-width: 640px) { .grid { grid-template-columns: 1fr; } }
</style>
