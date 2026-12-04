<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseInput from '@/components/ui/BaseInput.vue'
import BaseTable, { type TableColumn } from '@/components/ui/BaseTable.vue'
import StatusTag from '@/components/ui/StatusTag.vue'
import ErrorState from '@/components/ui/ErrorState.vue'
import { CREDENTIAL_STATUS_LABELS, labelOf } from '@/utils/labels'
import {
  createApiKey,
  createEmbedToken,
  fetchApiKeys,
  fetchEmbedTokens,
  revokeApiKey,
  revokeEmbedToken,
  type AdminRow,
} from '@/api/endpoints'

const tab = ref<'keys' | 'tokens'>('keys')
const keys = ref<AdminRow[]>([])
const tokens = ref<AdminRow[]>([])
const loading = ref(false)
const error = ref('')
const notice = ref('')

const keyColumns: TableColumn[] = [
  { key: 'name', title: '名称', width: '180px' },
  { key: 'keyPrefix', title: 'Key 前缀', width: '150px', mono: true },
  { key: 'scopes', title: '权限范围' },
  { key: 'ownerApp', title: '所属应用', width: '150px' },
  { key: 'status', title: '状态', width: '90px' },
  { key: 'expiresAt', title: '失效时间', width: '170px', mono: true },
  { key: 'actions', title: '操作', width: '90px' },
]
const tokenColumns: TableColumn[] = [
  { key: 'assistantRef', title: '智能体', width: '170px', mono: true },
  { key: 'origins', title: '允许来源' },
  { key: 'scopes', title: '权限范围', width: '180px' },
  { key: 'expiresAt', title: '失效时间', width: '170px', mono: true },
  { key: 'status', title: '状态', width: '90px' },
  { key: 'actions', title: '操作', width: '90px' },
]

const message = (e: unknown, fallback: string) => (e instanceof Error ? e.message : fallback)
const idOf = (row: AdminRow) => Number(row.apiKeyId ?? row.keyId ?? row.tokenId ?? row.id)
const fmt = (value: unknown) => (typeof value === 'string' && value ? value.replace('T', ' ').slice(0, 19) : '—')

/** 状态由 revoked_at / expires_at 推导（后端不返回 status 列）。 */
function statusOf(row: AdminRow): string {
  if (row.revokedAt) return 'REVOKED'
  const expires = row.expiresAt
  if (typeof expires === 'string' && expires) {
    const ts = Date.parse(expires)
    if (!Number.isNaN(ts) && ts <= Date.now()) return 'EXPIRED'
  }
  return 'ACTIVE'
}
const toneOf = (status: string): 'ok' | 'warning' | 'neutral' =>
  status === 'ACTIVE' ? 'ok' : status === 'EXPIRED' ? 'warning' : 'neutral'

async function load(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    const [k, t] = await Promise.all([fetchApiKeys(), fetchEmbedTokens()])
    keys.value = k
    tokens.value = t
  } catch (e) {
    error.value = message(e, '接口凭据加载失败')
  } finally {
    loading.value = false
  }
}
onMounted(load)

async function revoke(row: AdminRow): Promise<void> {
  if (!window.confirm('吊销后立即失效，确认继续？')) return
  try {
    if (tab.value === 'keys') await revokeApiKey(idOf(row))
    else await revokeEmbedToken(idOf(row))
    notice.value = '凭据已吊销'
    await load()
  } catch (e) {
    notice.value = message(e, '吊销失败')
  }
}

/* ---------- 签发 ---------- */
const open = ref(false)
const saving = ref(false)
const secretValue = ref('')
const tokenVisible = ref(false)
const copied = ref('')
const issued = ref<AdminRow | null>(null)

const scopeOptions = computed(() =>
  tab.value === 'keys'
    ? ['openapi:invoke', 'agent:chat', 'knowledge:read']
    : ['agent:chat', 'knowledge:read'],
)
const defaultScopes = computed(() => (tab.value === 'keys' ? ['openapi:invoke'] : ['agent:chat']))

const form = reactive({
  name: '',
  scopes: ['openapi:invoke'] as string[],
  extraScopes: '',
  ownerApp: '',
  assistantRef: '',
  origins: 'https://example.com',
  ttlS: '900',
})

function begin(): void {
  issued.value = null
  secretValue.value = ''
  tokenVisible.value = false
  copied.value = ''
  Object.assign(form, {
    name: '', scopes: [...defaultScopes.value], extraScopes: '', ownerApp: '',
    assistantRef: '', origins: 'https://example.com', ttlS: '900',
  })
  open.value = true
}

function allScopes(): string[] {
  const extra = form.extraScopes.split(',').map((x) => x.trim()).filter(Boolean)
  return [...new Set([...form.scopes, ...extra])]
}

function toggleScope(code: string): void {
  const index = form.scopes.indexOf(code)
  if (index >= 0) form.scopes.splice(index, 1)
  else form.scopes.push(code)
}

async function save(): Promise<void> {
  if (tab.value === 'keys' && !form.name.trim()) {
    notice.value = '请填写凭据名称'
    return
  }
  if (!form.assistantRef.trim() && tab.value === 'tokens') {
    notice.value = '请填写智能体引用'
    return
  }
  saving.value = true
  try {
    if (tab.value === 'keys') {
      const created = await createApiKey({
        name: form.name.trim(),
        scopes: allScopes(),
        ownerApp: form.ownerApp.trim() || null,
        assistantRef: form.assistantRef.trim() || null,
      })
      issued.value = created
      secretValue.value = String(created.apiKey ?? '')
    } else {
      const created = await createEmbedToken({
        assistantRef: form.assistantRef.trim(),
        origins: form.origins.split(',').map((x) => x.trim()).filter(Boolean),
        scopes: allScopes(),
        ttlS: Number(form.ttlS) || 900,
      })
      issued.value = created
      secretValue.value = String(created.token ?? '')
    }
    tokenVisible.value = true
    notice.value = '凭据已签发，请立即保存明文'
    await load()
  } catch (e) {
    notice.value = message(e, '签发失败')
  } finally {
    saving.value = false
  }
}

async function copyValue(): Promise<void> {
  if (!secretValue.value) return
  try {
    await navigator.clipboard.writeText(secretValue.value)
    copied.value = 'secret'
    window.setTimeout(() => { if (copied.value === 'secret') copied.value = '' }, 1600)
  } catch {
    notice.value = '浏览器不允许自动复制，请手动选中文本'
  }
}
</script>

<template>
  <div class="page">
    <header class="head">
      <div>
        <p class="kicker">系统配置 · 2-8</p>
        <h1>接口管理</h1>
        <p>管理外部应用调用凭据和嵌入式会话令牌，签发后仅显示一次明文</p>
      </div>
      <BaseButton type="primary" @click="begin">{{ tab === 'keys' ? '签发 API Key' : '签发内嵌令牌' }}</BaseButton>
    </header>

    <section class="endpoint">
      <div><span>OpenAI 兼容接口</span><code>POST /v1/chat/completions</code></div>
      <p>通过 <code>X-Api-Key</code> 或 Bearer 凭据调用，权限范围必须包含 <code>openapi:invoke</code></p>
    </section>

    <div class="tabs">
      <button :class="{ active: tab === 'keys' }" @click="tab = 'keys'">
        API Key <span>{{ keys.length }}</span>
      </button>
      <button :class="{ active: tab === 'tokens' }" @click="tab = 'tokens'">
        内嵌令牌 <span>{{ tokens.length }}</span>
      </button>
    </div>
    <div class="toolbar"><BaseButton @click="load">刷新</BaseButton><span v-if="notice">{{ notice }}</span></div>

    <ErrorState v-if="error" :text="error" @retry="load" />
    <BaseTable
      v-else-if="tab === 'keys'"
      :columns="keyColumns"
      :rows="keys"
      :loading="loading"
      row-key="apiKeyId"
    >
      <template #cell-scopes="{ value }">
        <code>{{ Array.isArray(value) ? value.join(', ') : value }}</code>
      </template>
      <template #cell-status="{ row }">
        <StatusTag :tone="toneOf(statusOf(row as AdminRow))" :text="labelOf(CREDENTIAL_STATUS_LABELS, statusOf(row as AdminRow))" />
      </template>
      <template #cell-expiresAt="{ value }"><span class="mono">{{ fmt(value) }}</span></template>
      <template #cell-actions="{ row }">
        <BaseButton
          type="danger"
          :disabled="statusOf(row as AdminRow) !== 'ACTIVE'"
          @click="revoke(row as AdminRow)"
        >吊销</BaseButton>
      </template>
    </BaseTable>

    <BaseTable
      v-else
      :columns="tokenColumns"
      :rows="tokens"
      :loading="loading"
      row-key="tokenId"
    >
      <template #cell-origins="{ value }">
        <code>{{ Array.isArray(value) ? value.join(', ') : value }}</code>
      </template>
      <template #cell-scopes="{ value }">
        <code>{{ Array.isArray(value) ? value.join(', ') : value }}</code>
      </template>
      <template #cell-status="{ row }">
        <StatusTag :tone="toneOf(statusOf(row as AdminRow))" :text="labelOf(CREDENTIAL_STATUS_LABELS, statusOf(row as AdminRow))" />
      </template>
      <template #cell-expiresAt="{ value }"><span class="mono">{{ fmt(value) }}</span></template>
      <template #cell-actions="{ row }">
        <BaseButton
          type="danger"
          :disabled="statusOf(row as AdminRow) !== 'ACTIVE'"
          @click="revoke(row as AdminRow)"
        >吊销</BaseButton>
      </template>
    </BaseTable>

    <BaseDrawer v-model:open="open" :title="tab === 'keys' ? '签发 API Key' : '签发内嵌令牌'" :width="600">
      <div class="form">
        <template v-if="!issued">
          <template v-if="tab === 'keys'">
            <BaseInput v-model="form.name" label="凭据名称" placeholder="如：监控平台对接" />
            <BaseInput v-model="form.ownerApp" label="所属应用" placeholder="如：monitoring" />
          </template>
          <BaseInput
            v-model="form.assistantRef"
            label="智能体引用（可选）"
            placeholder="如：default"
          />
          <BaseInput
            v-if="tab === 'tokens'"
            v-model="form.origins"
            label="允许来源（逗号分隔）"
            placeholder="https://ops.example.com"
          />

          <div class="scopes">
            <span class="label">权限范围</span>
            <div class="chips">
              <button
                v-for="code in scopeOptions"
                :key="code"
                type="button"
                :class="['chip', { on: form.scopes.includes(code) }]"
                @click="toggleScope(code)"
              >{{ code }}</button>
            </div>
            <BaseInput
              v-model="form.extraScopes"
              label="追加权限码（可选）"
              placeholder="逗号分隔，必须是已登记的权限码"
            />
          </div>

          <BaseInput v-if="tab === 'tokens'" v-model="form.ttlS" label="有效期（秒，60–3600）" />
          <p class="hint">权限码决定凭据可调用的工具与接口；未登记或拼写错误的权限码会被后端拒绝。</p>
        </template>

        <section v-else class="secret">
          <header>
            <strong>{{ tab === 'keys' ? 'API Key 已签发' : '内嵌令牌已签发' }}</strong>
            <span class="badge">仅此一次</span>
          </header>
          <p>请立即复制并保存到调用方密钥管理。关闭窗口后平台只保留哈希，无法再次查看。</p>
          <dl>
            <dt>{{ tab === 'keys' ? 'API Key' : '令牌' }}</dt>
            <dd>
              <code>{{ tokenVisible ? secretValue : `${secretValue.slice(0, 8)}••••••${secretValue.slice(-4)}` }}</code>
              <button type="button" class="link" @click="tokenVisible = !tokenVisible">{{ tokenVisible ? '隐藏' : '显示' }}</button>
              <button type="button" class="link" @click="copyValue">{{ copied === 'secret' ? '已复制' : '复制' }}</button>
            </dd>
            <dt>失效时间</dt>
            <dd><code>{{ fmt(issued.expiresAt) }}</code></dd>
            <dt>权限范围</dt>
            <dd><code>{{ (issued.scopes as string[] | undefined)?.join(', ') || allScopes().join(', ') }}</code></dd>
          </dl>
        </section>
        <p v-if="issued" class="hint">调用示例：<code>{{ tab === 'keys' ? 'X-Api-Key: <key>' : 'Authorization: Bearer <token>' }}</code></p>
      </div>
      <template #footer>
        <BaseButton @click="open = false">{{ issued ? '关闭' : '取消' }}</BaseButton>
        <BaseButton v-if="!issued" type="primary" :loading="saving" @click="save">确认签发</BaseButton>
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
.endpoint { display: flex; align-items: center; justify-content: space-between; gap: 24px; margin-top: 24px; padding: 16px 18px; border: 1px solid var(--line); border-radius: 12px; background: var(--panel); }
.endpoint > div { display: flex; align-items: center; gap: 16px; }
.endpoint span { color: var(--txt-3); font-size: 12px; }
code { color: var(--txt-2); font: 12px var(--font-mono); }
.endpoint p { color: var(--txt-3); font-size: 12px; }
.tabs { display: flex; gap: 4px; margin-top: 24px; border-bottom: 1px solid var(--line); }
.tabs button { height: 40px; padding: 0 14px; border: 0; border-bottom: 2px solid transparent; background: none; color: var(--txt-2); cursor: pointer; }
.tabs button.active { color: var(--txt); border-bottom-color: var(--acc); }
.tabs span { margin-left: 6px; color: var(--txt-3); font: 11px var(--font-mono); }
.toolbar { height: 64px; display: flex; align-items: center; gap: 12px; color: var(--ok); font-size: 12px; }
.form { display: flex; flex-direction: column; gap: 16px; }
.label { color: var(--txt-2); font-size: 12px; }
.scopes { display: flex; flex-direction: column; gap: 8px; }
.chips { display: flex; gap: 8px; flex-wrap: wrap; }
.chip { padding: 5px 10px; border: 1px solid var(--line); border-radius: 999px; background: var(--panel-2); color: var(--txt-3); font: 11.5px var(--font-mono); cursor: pointer; }
.chip.on { border-color: rgba(102, 163, 255, .55); background: var(--acc-12); color: var(--acc); }
.hint { color: var(--txt-3); font-size: 12px; line-height: 1.6; }
.hint code { color: var(--txt-2); }
.secret { padding: 16px; border: 1px solid rgba(226, 163, 54, .3); border-radius: 12px; background: var(--warn-bg); }
.secret header { display: flex; align-items: center; justify-content: space-between; }
.secret strong { font-weight: 500; }
.secret p { margin: 4px 0 12px; color: var(--txt-2); font-size: 12px; line-height: 1.6; }
.secret dl { display: grid; grid-template-columns: 78px minmax(0, 1fr); gap: 10px 12px; font-size: 12.5px; }
.secret dt { color: var(--txt-3); }
.secret dd { display: flex; align-items: center; gap: 8px; min-width: 0; flex-wrap: wrap; }
.secret code { overflow-wrap: anywhere; }
.badge { padding: 2px 8px; border: 1px solid var(--line-hi); border-radius: 999px; color: var(--txt-2); font-size: 11px; }
.link { padding: 0; border: 0; background: none; color: var(--acc); font-size: 12px; cursor: pointer; }
</style>
