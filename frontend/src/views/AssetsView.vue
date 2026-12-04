<script setup lang="ts">
/* 资产管理（M1-AS-01 前端补齐）：资产登记 / 映射解析 / 待人工绑定。
 * 后端：core/api/v1/assets.py（POST /assets、POST /assets/resolve、
 * GET /asset-match-pending、POST /asset-match-pending/{id}/bind）。
 * 说明：后端暂无“资产全量查询”，页面只做登记与解析闭环，不伪造列表。 */
import { onMounted, reactive, ref } from 'vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseInput from '@/components/ui/BaseInput.vue'
import BaseTable, { type TableColumn } from '@/components/ui/BaseTable.vue'
import EmptyState from '@/components/ui/EmptyState.vue'
import ErrorState from '@/components/ui/ErrorState.vue'
import StatusTag from '@/components/ui/StatusTag.vue'
import { COMMON_STATUS_LABELS, labelOf } from '@/utils/labels'
import {
  bindAssetPending,
  createAsset,
  fetchAssetPending,
  resolveAsset,
} from '@/api/endpoints'
import type { AssetDto, AssetMatchPendingDto, AssetType } from '@/api/types'

const ASSET_TYPES: AssetType[] = [
  'BusinessSystem',
  'Application',
  'Service',
  'Host',
  'DatabaseInstance',
  'Middleware',
]

const message = (e: unknown, fallback: string) => (e instanceof Error ? e.message : fallback)

/* ---------- 待人工绑定 ---------- */
const pending = ref<AssetMatchPendingDto[]>([])
function pendingLabel(): string {
  return `${pending.value.length} 条待处理`
}
const pendingLoading = ref(false)
const pendingError = ref('')
const notice = ref('')

const pendingColumns: TableColumn[] = [
  { key: 'pendingId', title: 'ID', width: '70px', mono: true },
  { key: 'sourceType', title: '来源类型', width: '150px', mono: true },
  { key: 'externalKey', title: '外部键' },
  { key: 'environment', title: '环境', width: '110px', mono: true },
  { key: 'reason', title: '原因', width: '160px' },
  { key: 'status', title: '状态', width: '100px' },
  { key: 'actions', title: '操作', width: '100px' },
]

async function loadPending(): Promise<void> {
  pendingLoading.value = true
  pendingError.value = ''
  try {
    pending.value = await fetchAssetPending()
  } catch (e) {
    pendingError.value = message(e, '待绑定列表加载失败')
  } finally {
    pendingLoading.value = false
  }
}

/* ---------- 登记 ---------- */
const form = reactive({
  assetType: 'Host' as AssetType,
  name: '',
  sourceType: '',
  externalKey: '',
  environment: 'default',
  business: '',
  managedBy: '',
  locatedIn: '',
  aliases: '',
})
const formError = ref('')
const formBusy = ref(false)
const created = ref<AssetDto | null>(null)

function parseAliases(value: string): string[] {
  return value
    .split(/[,，\s]+/)
    .map((x) => x.trim())
    .filter(Boolean)
}

async function submitCreate(): Promise<void> {
  formError.value = ''
  created.value = null
  if (!form.name.trim()) return void (formError.value = '请填写资产名称')
  if (!form.sourceType.trim()) return void (formError.value = '请填写来源类型（如 CMDB / PROBE）')
  if (!form.externalKey.trim()) return void (formError.value = '请填写外部键')
  formBusy.value = true
  try {
    const body = {
      assetType: form.assetType,
      name: form.name.trim(),
      sourceType: form.sourceType.trim(),
      externalKey: form.externalKey.trim(),
      environment: form.environment.trim() || 'default',
      business: form.business.trim() || null,
      managedBy: form.managedBy.trim() || null,
      locatedIn: form.locatedIn.trim() || null,
      aliases: parseAliases(form.aliases),
    }
    created.value = await createAsset(body)
    notice.value = `资产已登记：#${created.value.assetId}（${created.value.publicId}）`
  } catch (e) {
    formError.value = message(e, '资产登记失败')
  } finally {
    formBusy.value = false
  }
}

/* ---------- 映射解析 ---------- */
const resolveForm = reactive({ sourceType: '', externalKey: '', environment: 'default' })
const resolveError = ref('')
const resolveBusy = ref(false)
const resolveResult = ref<{ assetId: number | null } | null>(null)

async function submitResolve(): Promise<void> {
  resolveError.value = ''
  resolveResult.value = null
  if (!resolveForm.sourceType.trim() || !resolveForm.externalKey.trim()) {
    resolveError.value = '来源类型与外部键均为必填'
    return
  }
  resolveBusy.value = true
  try {
    resolveResult.value = await resolveAsset({
      sourceType: resolveForm.sourceType.trim(),
      externalKey: resolveForm.externalKey.trim(),
      environment: resolveForm.environment.trim() || 'default',
    })
    if (resolveResult.value.assetId === null) {
      notice.value = '未唯一命中，已写入待人工绑定队列'
      await loadPending()
    } else {
      notice.value = `唯一命中资产 #${resolveResult.value.assetId}`
    }
  } catch (e) {
    resolveError.value = message(e, '映射解析失败')
  } finally {
    resolveBusy.value = false
  }
}

/* ---------- 人工绑定 ---------- */
const bindOpen = ref(false)
const bindTarget = ref<AssetMatchPendingDto | null>(null)
const bindAssetId = ref('')
const bindError = ref('')
const bindBusy = ref(false)

function openBind(row: AssetMatchPendingDto): void {
  bindTarget.value = row
  bindAssetId.value = ''
  bindError.value = ''
  bindOpen.value = true
}

async function submitBind(): Promise<void> {
  bindError.value = ''
  const assetId = Number(bindAssetId.value.trim())
  if (!Number.isInteger(assetId) || assetId <= 0) {
    bindError.value = '资产 ID 必须是正整数'
    return
  }
  if (!bindTarget.value) return
  bindBusy.value = true
  try {
    await bindAssetPending(bindTarget.value.pendingId, assetId)
    notice.value = `待处理 #${bindTarget.value.pendingId} 已绑定到资产 #${assetId}`
    bindOpen.value = false
    await loadPending()
  } catch (e) {
    bindError.value = message(e, '绑定失败')
  } finally {
    bindBusy.value = false
  }
}

onMounted(loadPending)
</script>

<template>
  <div class="page">
    <header class="head">
      <div>
        <p class="kicker">通用配置 · 资产管理</p>
        <h1>资产管理</h1>
        <p>登记资产与跨源别名；映射解析唯一命中直接返回，多义/无命中进入待人工绑定队列。</p>
      </div>
      <BaseButton @click="loadPending">刷新待绑定</BaseButton>
    </header>

    <p v-if="notice" class="notice">{{ notice }}</p>

    <section class="card">
      <header class="card-head">
        <div>
          <h2>待人工绑定</h2>
          <p class="hint">来自告警/CMDB 映射的 MULTI / ZERO 分支；绑定后写入 resolved_asset_id。</p>
        </div>
        <StatusTag tone="warning" :text="pendingLabel()" />
      </header>
      <ErrorState v-if="pendingError" :text="pendingError" @retry="loadPending" />
      <BaseTable
        v-else
        :columns="pendingColumns"
        :rows="pending"
        :loading="pendingLoading"
        row-key="pendingId"
      >
        <template #cell-status="{ value }">
          <StatusTag tone="warning" :text="labelOf(COMMON_STATUS_LABELS, value)" />
        </template>
        <template #cell-actions="{ row }">
          <BaseButton @click="openBind(row as AssetMatchPendingDto)">绑定</BaseButton>
        </template>
        <template #empty><EmptyState text="没有待人工绑定的映射" /></template>
      </BaseTable>
    </section>

    <div class="grid">
      <section class="card">
        <header class="card-head">
          <div>
            <h2>资产登记</h2>
            <p class="hint">唯一键为（来源类型, 外部键, 环境）；同一外部键可挂多个别名用于跨源匹配。</p>
          </div>
        </header>
        <div class="form">
          <label class="field">
            <span>资产类型</span>
            <select v-model="form.assetType">
              <option v-for="t in ASSET_TYPES" :key="t" :value="t">{{ t }}</option>
            </select>
          </label>
          <BaseInput v-model="form.name" label="名称" placeholder="order-db-01" />
          <div class="row2">
            <BaseInput v-model="form.sourceType" label="来源类型" placeholder="CMDB" />
            <BaseInput v-model="form.externalKey" label="外部键" placeholder="ci-123456" />
          </div>
          <div class="row2">
            <BaseInput v-model="form.environment" label="环境" placeholder="default" />
            <BaseInput v-model="form.business" label="业务（可选）" placeholder="交易域" />
          </div>
          <div class="row2">
            <BaseInput v-model="form.managedBy" label="负责团队（可选）" placeholder="DBA" />
            <BaseInput v-model="form.locatedIn" label="位置（可选）" placeholder="机房 A" />
          </div>
          <BaseInput v-model="form.aliases" label="别名（可选，逗号分隔）" placeholder="order-db, 订单库" />
          <p v-if="formError" class="err" role="alert">{{ formError }}</p>
          <div v-if="created" class="result">
            已登记：#{{ created.assetId }} · {{ created.publicId }} · {{ created.assetType }} ·
            {{ created.name }}（{{ created.environment }}）
          </div>
          <BaseButton type="primary" :loading="formBusy" @click="submitCreate">登记资产</BaseButton>
        </div>
      </section>

      <section class="card">
        <header class="card-head">
          <div>
            <h2>映射解析</h2>
            <p class="hint">告警/工单入库前用同一唯一键查资产；无唯一命中会落待绑定队列，不自动猜。</p>
          </div>
        </header>
        <div class="form">
          <div class="row2">
            <BaseInput v-model="resolveForm.sourceType" label="来源类型" placeholder="CMDB" />
            <BaseInput v-model="resolveForm.externalKey" label="外部键" placeholder="ci-123456" />
          </div>
          <BaseInput v-model="resolveForm.environment" label="环境" placeholder="default" />
          <p v-if="resolveError" class="err" role="alert">{{ resolveError }}</p>
          <div v-if="resolveResult" class="result">
            <template v-if="resolveResult.assetId === null">
              未唯一命中：已进入待人工绑定队列。
            </template>
            <template v-else>唯一命中：资产 #{{ resolveResult.assetId }}</template>
          </div>
          <BaseButton type="primary" :loading="resolveBusy" @click="submitResolve">解析</BaseButton>
        </div>
      </section>
    </div>

    <BaseDrawer v-model:open="bindOpen" title="人工绑定资产" :width="480">
      <div v-if="bindTarget" class="form">
        <div class="summary">
          <span>待处理</span><strong class="mono">#{{ bindTarget.pendingId }}</strong>
          <span>来源</span><strong class="mono">{{ bindTarget.sourceType }}</strong>
          <span>外部键</span><strong class="mono">{{ bindTarget.externalKey }}</strong>
          <span>环境</span><strong class="mono">{{ bindTarget.environment }}</strong>
          <span>原因</span><strong>{{ bindTarget.reason || '—' }}</strong>
        </div>
        <BaseInput v-model="bindAssetId" label="目标资产 ID" placeholder="例如：123" />
        <p class="hint">只接受已存在资产；绑定后该待处理项置 RESOLVED，可用“刷新待绑定”确认。</p>
        <p v-if="bindError" class="err" role="alert">{{ bindError }}</p>
      </div>
      <template #footer>
        <BaseButton @click="bindOpen = false">取消</BaseButton>
        <BaseButton type="primary" :loading="bindBusy" @click="submitBind">确认绑定</BaseButton>
      </template>
    </BaseDrawer>
  </div>
</template>

<style scoped>
.page { width: 100%; padding: 28px 32px 32px; display: flex; flex-direction: column; gap: 16px; }
.head { display: flex; align-items: flex-end; justify-content: space-between; gap: 16px; }
.kicker { margin-bottom: 8px; color: var(--acc); font: 12px/1 var(--font-mono); }
h1 { font-size: 28px; font-weight: 500; }
.head p:last-child { margin-top: 8px; color: var(--txt-2); font-size: 13px; }
.card { border: 1px solid var(--line); border-radius: 12px; background: var(--panel); padding: 16px; min-width: 0; }
.card-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; margin-bottom: 10px; }
.card-head h2 { margin: 0 0 4px; font-size: 15px; }
.hint { margin: 0; color: var(--txt-3); font-size: 12px; line-height: 1.6; }
.grid { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
.form { display: flex; flex-direction: column; gap: 12px; padding-top: 4px; }
.field { display: flex; flex-direction: column; gap: 6px; color: var(--txt-2); font-size: 12px; }
.field select { height: 32px; padding: 0 10px; border: 1px solid var(--line); border-radius: 6px; background: var(--panel-2); color: var(--txt); }
.row2 { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.notice { color: var(--ok); font-size: 12px; margin: 0; }
.err { color: var(--sev); font-size: 12px; margin: 0; }
.result { padding: 10px 12px; border-radius: 8px; background: var(--panel-2); font-size: 12px; color: var(--txt-2); }
.summary { display: flex; align-items: center; gap: 8px 12px; flex-wrap: wrap; padding: 10px 12px; border-radius: 8px; background: var(--panel-2); font-size: 12px; color: var(--txt-3); }
.summary strong { color: var(--txt-strong); font-weight: 500; }
.mono { font-family: var(--font-mono); }
@media (max-width: 1100px) { .grid { grid-template-columns: 1fr; } }
</style>
