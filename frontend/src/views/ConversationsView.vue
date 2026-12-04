<script setup lang="ts">
/* 对话管理（M4-13）：
 * - 助手默认策略：表单由后端 /assistant/conversation-policy/schema 渲染，
 *   保存走 PUT /assistant/config（全量字段 + conversation_policy + CAS），
 *   发布后才会进入活动快照并影响运行时。
 * - 单会话覆盖：GET/PUT /conversations/{id}/policy（state_revision CAS），
 *   只允许记忆开关与短期窗口，清除后回落到助手默认。
 * 旧路由 /conversations 保留为纯历史对话列表。 */
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import BaseTable, { type TableColumn } from '@/components/ui/BaseTable.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import ErrorState from '@/components/ui/ErrorState.vue'
import EmptyState from '@/components/ui/EmptyState.vue'
import StatusTag from '@/components/ui/StatusTag.vue'
import { COMMON_STATUS_LABELS, labelOf } from '@/utils/labels'
import {
  deletePreference,
  fetchAssistantConfigs,
  fetchConversation,
  fetchConversationMessages,
  fetchConversationPolicy,
  fetchConversationPolicySchema,
  fetchConversations,
  fetchPreferences,
  saveAssistantConfig,
  savePreference,
  updateConversationPolicy,
  type AdminRow,
} from '@/api/endpoints'
import type {
  AssistantConfigDto,
  ConversationPolicyDto,
  ConversationPolicyFieldDto,
  ConversationPolicySchemaDto,
  ConversationPolicyViewDto,
  UserPreferenceDto,
} from '@/api/types'

const route = useRoute()
const isConfigPage = computed(() => route.name === 'conversation-config')
const pageTitle = computed(() => (isConfigPage.value ? '对话管理' : '历史对话'))

const rows = ref<AdminRow[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const loading = ref(false)
const error = ref('')
const notice = ref('')

function message(e: unknown, fallback: string): string {
  return e instanceof Error ? e.message : fallback
}

const columns: TableColumn[] = [
  { key: 'conversationId', title: '会话标识', width: '260px', mono: true },
  { key: 'createdAt', title: '创建时间', width: '190px', mono: true },
  { key: 'lastActiveAt', title: '最近活跃', width: '190px', mono: true },
  { key: 'actions', title: '操作', width: '120px' },
]
const prefColumns: TableColumn[] = [
  { key: 'key', title: '偏好键', width: '200px', mono: true },
  { key: 'preview', title: '值', mono: true },
  { key: 'revision', title: '修订', width: '80px' },
  { key: 'updatedAt', title: '更新时间', width: '190px', mono: true },
  { key: 'actions', title: '操作', width: '150px' },
]
const get = (row: AdminRow, ...keys: string[]) =>
  keys.map((k) => row[k]).find((v) => v !== undefined && v !== null)
const idOf = (row: AdminRow) =>
  String(get(row, 'publicId', 'conversationId', 'sessionId', 'id') ?? '')

async function load(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    const r = await fetchConversations(page.value, pageSize)
    rows.value = r.items
    total.value = r.total
  } catch (e) {
    error.value = message(e, '会话列表加载失败')
  } finally {
    loading.value = false
  }
}
onMounted(load)
watch(page, load)

/* ---------- 助手默认策略 ---------- */
const schema = ref<ConversationPolicySchemaDto | null>(null)
const configs = ref<AssistantConfigDto[]>([])
const selectedConfigId = ref<number | null>(null)
const policyForm = reactive<Record<string, boolean | number>>({})
const policyLoading = ref(false)
const policySaving = ref(false)
const policyError = ref('')

const selectedConfig = computed(
  () => configs.value.find((c) => c.config_id === selectedConfigId.value) ?? null,
)
const policyGroups = computed(() => {
  const groups = new Map<string, ConversationPolicyFieldDto[]>()
  for (const field of schema.value?.fields ?? []) {
    const list = groups.get(field.group) ?? []
    list.push(field)
    groups.set(field.group, list)
  }
  return [...groups.entries()].map(([name, fields]) => ({ name, fields }))
})

function boolValue(key: string): boolean {
  return Boolean(policyForm[key])
}

function intValue(key: string): number {
  const value = Number(policyForm[key])
  return Number.isFinite(value) ? value : 0
}

function setBool(key: string, event: Event): void {
  policyForm[key] = (event.target as HTMLInputElement).checked
}

function setInt(key: string, event: Event): void {
  policyForm[key] = Number((event.target as HTMLInputElement).value)
}

function fillPolicy(policy: ConversationPolicyDto): void {
  for (const field of schema.value?.fields ?? []) {
    policyForm[field.key] = policy[field.key] as boolean | number
  }
}

function currentPolicy(): ConversationPolicyDto {
  const out: Record<string, boolean | number> = {}
  for (const field of schema.value?.fields ?? []) {
    out[field.key] = field.type === 'boolean' ? boolValue(field.key) : intValue(field.key)
  }
  return out as unknown as ConversationPolicyDto
}

async function loadPolicyPage(): Promise<void> {
  if (!isConfigPage.value) return
  policyLoading.value = true
  policyError.value = ''
  try {
    const [s, list] = await Promise.all([
      fetchConversationPolicySchema(),
      fetchAssistantConfigs(),
    ])
    schema.value = s
    configs.value = list
    if (selectedConfigId.value == null && list.length) {
      selectedConfigId.value = list[0].config_id
    }
    if (selectedConfig.value) fillPolicy(selectedConfig.value.conversation_policy)
  } catch (e) {
    policyError.value = message(e, '对话策略加载失败')
  } finally {
    policyLoading.value = false
  }
}

watch(selectedConfigId, () => {
  if (selectedConfig.value) fillPolicy(selectedConfig.value.conversation_policy)
})

async function savePolicy(): Promise<void> {
  const config = selectedConfig.value
  if (!config || !schema.value) return
  policySaving.value = true
  policyError.value = ''
  try {
    const saved = await saveAssistantConfig({
      name: config.name,
      capability_routes: config.capability_routes,
      knowledge_set_ids: config.knowledge_set_ids,
      asset_scope_id: config.asset_scope_id,
      rule_set_id: config.rule_set_id,
      tool_set_id: config.tool_set_id,
      tool_enabled: config.tool_enabled,
      prompt_template_ref: config.prompt_template_ref,
      conversation_policy: currentPolicy(),
      config_id: config.config_id,
      expected_revision: config.revision,
    })
    notice.value = `策略草稿已保存（修订 ${saved.revision}）；发布后才会影响线上会话`
    configs.value = configs.value.map((c) =>
      c.config_id === saved.config_id ? saved : c,
    )
    fillPolicy(saved.conversation_policy)
  } catch (e) {
    policyError.value = message(e, '策略保存失败')
  } finally {
    policySaving.value = false
  }
}

onMounted(loadPolicyPage)
watch(isConfigPage, loadPolicyPage)

/* ---------- 我的长期偏好（M4-17） ---------- */
const prefs = ref<UserPreferenceDto[]>([])
const prefsLoading = ref(false)
const prefsError = ref('')
const prefDrawerOpen = ref(false)
const prefSaving = ref(false)
const prefForm = reactive({ key: '', value: '{}', revision: 0, editing: false })

const prefRows = computed<AdminRow[]>(() =>
  prefs.value.map((p) => ({
    key: p.key,
    preview: JSON.stringify(p.value),
    revision: p.revision,
    updatedAt: p.updated_at ?? '',
    raw: p,
  })),
)

async function loadPrefs(): Promise<void> {
  if (!isConfigPage.value) return
  prefsLoading.value = true
  prefsError.value = ''
  try {
    prefs.value = await fetchPreferences()
  } catch (e) {
    prefsError.value = message(e, '长期偏好加载失败')
  } finally {
    prefsLoading.value = false
  }
}

function openPref(row?: AdminRow): void {
  const raw = row?.raw as UserPreferenceDto | undefined
  prefForm.key = raw?.key ?? ''
  prefForm.value = raw ? JSON.stringify(raw.value, null, 2) : '{}'
  prefForm.revision = raw?.revision ?? 0
  prefForm.editing = Boolean(raw)
  prefDrawerOpen.value = true
}

async function submitPref(): Promise<void> {
  const key = prefForm.key.trim()
  if (!key) {
    prefsError.value = '请填写偏好键'
    return
  }
  let value: unknown
  try {
    value = JSON.parse(prefForm.value || '{}')
  } catch {
    prefsError.value = '偏好值不是合法 JSON'
    return
  }
  if (typeof value !== 'object' || value === null || Array.isArray(value)) {
    prefsError.value = '偏好值必须是 JSON 对象'
    return
  }
  prefSaving.value = true
  prefsError.value = ''
  try {
    await savePreference(key, {
      value: value as Record<string, unknown>,
      expected_revision: prefForm.editing ? prefForm.revision : null,
    })
    prefDrawerOpen.value = false
    notice.value = '长期偏好已保存；长期记忆开启时下轮会话生效'
    await loadPrefs()
  } catch (e) {
    prefsError.value = message(e, '长期偏好保存失败')
  } finally {
    prefSaving.value = false
  }
}

async function removePref(row: AdminRow): Promise<void> {
  const raw = row.raw as UserPreferenceDto | undefined
  if (!raw) return
  if (!window.confirm(`删除偏好 ${raw.key}？删除后不再随会话装载。`)) return
  prefsError.value = ''
  try {
    await deletePreference(raw.key, raw.revision)
    notice.value = `偏好 ${raw.key} 已删除`
    await loadPrefs()
  } catch (e) {
    prefsError.value = message(e, '长期偏好删除失败')
  }
}

onMounted(loadPrefs)
watch(isConfigPage, loadPrefs)

/* ---------- 会话详情 + 单会话覆盖 ---------- */
const detailOpen = ref(false)
const detail = ref<AdminRow | null>(null)
const messages = ref<AdminRow[]>([])
const detailLoading = ref(false)
const policy = ref<ConversationPolicyViewDto | null>(null)
const override = reactive({ memory: '', long_term: '', window: '' })
const overrideSaving = ref(false)
const overrideError = ref('')

function content(row: AdminRow): string {
  return String(get(row, 'content', 'text', 'message', 'body') ?? '—')
}
function role(row: AdminRow): string {
  return String(get(row, 'role', 'messageRole', 'senderType') ?? 'MESSAGE')
}

function resetOverride(view: ConversationPolicyViewDto | null): void {
  const o = view?.overrides ?? {}
  override.memory = o.memory_enabled == null ? '' : String(o.memory_enabled)
  override.long_term =
    o.long_term_memory_enabled == null ? '' : String(o.long_term_memory_enabled)
  override.window = o.short_term_window == null ? '' : String(o.short_term_window)
}

async function inspect(row: AdminRow): Promise<void> {
  const id = idOf(row)
  if (!id) return
  detailOpen.value = true
  detailLoading.value = true
  detail.value = null
  messages.value = []
  policy.value = null
  overrideError.value = ''
  try {
    const [d, m, p] = await Promise.all([
      fetchConversation(id),
      fetchConversationMessages(id),
      fetchConversationPolicy(id),
    ])
    detail.value = d
    messages.value = m
    policy.value = p
    resetOverride(p)
  } catch (e) {
    overrideError.value = message(e, '会话详情加载失败')
  } finally {
    detailLoading.value = false
  }
}

async function saveOverride(): Promise<void> {
  if (!policy.value) return
  const body: {
    memory_enabled?: boolean
    long_term_memory_enabled?: boolean
    short_term_window?: number
    clear_keys: string[]
    expected_revision: number
  } = {
    clear_keys: [],
    expected_revision: policy.value.state_revision,
  }
  if (override.memory === '') body.clear_keys.push('memory_enabled')
  else body.memory_enabled = override.memory === 'true'
  if (override.long_term === '') body.clear_keys.push('long_term_memory_enabled')
  else body.long_term_memory_enabled = override.long_term === 'true'
  if (override.window.trim() === '') body.clear_keys.push('short_term_window')
  else body.short_term_window = Number(override.window)

  overrideSaving.value = true
  overrideError.value = ''
  try {
    const updated = await updateConversationPolicy(policy.value.conversation_id, body)
    policy.value = updated
    resetOverride(updated)
    notice.value = '当前会话策略已更新'
  } catch (e) {
    overrideError.value = message(e, '会话策略保存失败')
  } finally {
    overrideSaving.value = false
  }
}

function policySummary(view: ConversationPolicyViewDto | null): string {
  if (!view) return '—'
  const p = view.policy
  return [
    p.memory_enabled ? '记忆开' : '记忆关',
    p.long_term_memory_enabled ? '长期记忆开' : '长期记忆关',
    `短期窗口 ${p.short_term_window} 条`,
    `预算 ${p.context_token_budget} token`,
    p.summary_enabled ? `摘要 ${p.summary_trigger_rounds}/${p.summary_keep_rounds} 轮` : '摘要关',
  ].join(' · ')
}

function tone(status: string): 'ok' | 'warning' | 'neutral' | 'critical' {
  if (status === 'PUBLISHED' || status === 'ACTIVE') return 'ok'
  if (status === 'DISABLED' || status === 'SUPERSEDED') return 'neutral'
  if (status === 'DRAFT' || status === 'READY') return 'warning'
  return 'critical'
}
</script>

<template>
  <div class="conversations">
    <header class="page-head">
      <div>
        <h2 class="page-title">{{ pageTitle }}</h2>
        <p class="hint">
          会话列表来自真实 conversation 服务，仅展示当前用户有权访问的记录。
          <template v-if="isConfigPage">
            默认策略随智能体版本发布/回滚；单会话覆盖只影响当前会话，清除后回落默认。
          </template>
        </p>
      </div>
      <BaseButton @click="load">刷新</BaseButton>
    </header>

    <!-- 助手默认策略 -->
    <section v-if="isConfigPage" class="card">
      <header class="card-head">
        <div>
          <h3 class="card-title">助手默认策略</h3>
          <p class="hint">
            字段目录由后端契约生成。保存只改草稿，需到「智能体配置」发布后生效。
          </p>
        </div>
        <span v-if="notice" class="notice">{{ notice }}</span>
      </header>

      <ErrorState v-if="policyError" :text="policyError" @retry="loadPolicyPage" />
      <p v-else-if="policyLoading" class="caption">加载中</p>
      <template v-else>
        <div v-if="!configs.length" class="empty-box">
          <EmptyState text="尚无智能体配置" />
          <p class="hint">先到「智能体配置」新建草稿，再回来设置对话策略。</p>
        </div>
        <template v-else>
          <label class="field">
            <span class="label">配置对象</span>
            <select v-model.number="selectedConfigId">
              <option v-for="c in configs" :key="c.config_id" :value="c.config_id">
                {{ c.name }} · {{ labelOf(COMMON_STATUS_LABELS, c.status) }} · 修订 {{ c.revision }}
              </option>
            </select>
          </label>

          <div v-if="selectedConfig" class="policy-meta">
            <StatusTag :tone="tone(selectedConfig.status)" :text="labelOf(COMMON_STATUS_LABELS, selectedConfig.status)" />
            <span class="caption">当前修订 {{ selectedConfig.revision }}</span>
            <span class="caption">保存使用 CAS，冲突会提示刷新</span>
          </div>

          <div class="policy-groups">
            <fieldset v-for="group in policyGroups" :key="group.name" class="policy-group">
              <legend>{{ group.name }}</legend>
              <label v-for="field in group.fields" :key="field.key" class="policy-field">
                <span class="policy-label">
                  {{ field.label }}
                  <em class="caption">{{ field.key }}</em>
                </span>
                <span class="policy-control">
                  <input
                    v-if="field.type === 'boolean'"
                    type="checkbox"
                    :checked="boolValue(field.key)"
                    @change="setBool(field.key, $event)"
                  />
                  <input
                    v-else
                    type="number"
                    class="num"
                    :value="intValue(field.key)"
                    :min="field.min"
                    :max="field.max"
                    @input="setInt(field.key, $event)"
                  />
                  <em class="caption">{{ field.description }}</em>
                  <em v-if="field.enforced === false" class="caption warn">
                    声明值：到期清理由运维任务执行
                  </em>
                </span>
              </label>
            </fieldset>
          </div>

          <div class="card-foot">
            <BaseButton type="primary" :loading="policySaving" @click="savePolicy">
              保存策略草稿
            </BaseButton>
          </div>
        </template>
      </template>
    </section>

    <!-- 我的长期偏好 -->
    <section v-if="isConfigPage" class="card">
      <header class="card-head">
        <div>
          <h3 class="card-title">我的长期偏好</h3>
          <p class="hint">
            长期记忆只保存你显式设置的偏好，不向量化历史对话。仅在会话生效策略开启
            「长期记忆」时随上下文装载；删除后立即停止装载。
          </p>
        </div>
        <BaseButton @click="openPref()">新增偏好</BaseButton>
      </header>
      <ErrorState v-if="prefsError && !prefs.length" :text="prefsError" @retry="loadPrefs" />
      <p v-else-if="prefsError" class="err" role="alert">{{ prefsError }}</p>
      <BaseTable :columns="prefColumns" :rows="prefRows" :loading="prefsLoading" row-key="key">
        <template #cell-preview="{ row }">
          <span class="pref-preview">{{ get(row as AdminRow, 'preview') ?? '{}' }}</span>
        </template>
        <template #cell-actions="{ row }">
          <div class="row-actions">
            <BaseButton @click="openPref(row as AdminRow)">编辑</BaseButton>
            <BaseButton @click="removePref(row as AdminRow)">删除</BaseButton>
          </div>
        </template>
        <template #empty>
          <EmptyState text="尚未设置长期偏好；新增后仅在长期记忆开启时生效" />
        </template>
      </BaseTable>
    </section>

    <!-- 会话列表 -->
    <section class="card">
      <header class="card-head">
        <h3 class="card-title">会话列表</h3>
        <span class="caption">共 {{ total }} 条 · 第 {{ page }} 页</span>
      </header>
      <ErrorState v-if="error && !rows.length" :text="error" @retry="load" />
      <BaseTable v-else :columns="columns" :rows="rows" :loading="loading" row-key="conversationId">
        <template #cell-actions="{ row }">
          <BaseButton @click="inspect(row as AdminRow)">查看</BaseButton>
        </template>
        <template #empty>
          <EmptyState text="当前账号尚无会话记录" />
        </template>
      </BaseTable>
      <footer class="pager">
        <BaseButton :disabled="page <= 1" @click="page -= 1">上一页</BaseButton>
        <BaseButton :disabled="page * pageSize >= total" @click="page += 1">下一页</BaseButton>
      </footer>
    </section>

    <!-- 长期偏好编辑 -->
    <BaseDrawer v-model:open="prefDrawerOpen" title="长期偏好" :width="560">
      <label class="field">
        <span class="label">偏好键</span>
        <input
          v-model="prefForm.key"
          :disabled="prefForm.editing"
          placeholder="如 response_style"
        />
      </label>
      <label class="field pref-field">
        <span class="label">偏好值（JSON 对象）</span>
        <textarea v-model="prefForm.value" rows="10" spellcheck="false" />
      </label>
      <p class="hint">
        值必须是 JSON 对象，例如 {"tone": "concise"}。偏好键创建后不可改名，可删除后重建。
      </p>
      <p v-if="prefsError" class="err" role="alert">{{ prefsError }}</p>
      <template #footer>
        <BaseButton @click="prefDrawerOpen = false">取消</BaseButton>
        <BaseButton type="primary" :loading="prefSaving" @click="submitPref">保存</BaseButton>
      </template>
    </BaseDrawer>

    <!-- 会话详情 -->
    <BaseDrawer v-model:open="detailOpen" title="会话详情与策略" :width="760">
      <p v-if="detailLoading" class="caption">加载中</p>
      <template v-else>
        <div v-if="detail" class="meta">
          <span>会话</span>
          <strong class="mono">{{ idOf(detail) }}</strong>
          <span>消息 {{ messages.length }} 条</span>
        </div>

        <section class="detail-block">
          <header class="block-head">
            <h4>生效策略</h4>
            <span class="caption">
              来源：{{ policy?.sources.assistant === 'ACTIVE_RELEASE' ? '助手活动发布' : '内置默认' }}
              <template v-if="policy?.sources.assistant_ref">
                · {{ policy.sources.assistant_ref.name }} v{{ policy.sources.assistant_ref.release_version }}
              </template>
            </span>
          </header>
          <p class="policy-summary mono">{{ policySummary(policy) }}</p>

          <div class="override-grid">
            <label class="field">
              <span class="label">会话记忆</span>
              <select v-model="override.memory">
                <option value="">继承助手默认</option>
                <option value="true">启用</option>
                <option value="false">停用</option>
              </select>
            </label>
            <label class="field">
              <span class="label">长期记忆</span>
              <select v-model="override.long_term">
                <option value="">继承助手默认</option>
                <option value="true">启用</option>
                <option value="false">停用</option>
              </select>
            </label>
            <label class="field">
              <span class="label">短期窗口（1–50 条）</span>
              <input v-model="override.window" type="number" min="1" max="50" class="num" placeholder="继承" />
            </label>
          </div>
          <p class="hint">
            覆盖只写 session_state.dynamic_state_json；清除某项即回落到助手默认。
            <template v-if="policy">当前修订 {{ policy.state_revision }}。</template>
          </p>
          <p v-if="overrideError" class="err" role="alert">{{ overrideError }}</p>
          <BaseButton type="primary" :loading="overrideSaving" @click="saveOverride">
            保存当前会话策略
          </BaseButton>
        </section>

        <div class="message-list">
          <article
            v-for="(item, index) in messages"
            :key="String(get(item, 'messageId', 'id') ?? index)"
            :class="['message', role(item).toLowerCase()]"
          >
            <header>
              <strong>{{ role(item) }}</strong>
              <span class="mono">{{ get(item, 'createdAt', 'timestamp') ?? '' }}</span>
            </header>
            <p>{{ content(item) }}</p>
          </article>
          <p v-if="!messages.length" class="empty">该会话暂无消息</p>
        </div>
      </template>
    </BaseDrawer>
  </div>
</template>

<style scoped>
.conversations {
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding: 28px 32px 32px;
}
.page-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
}
.page-title {
  margin: 0 0 6px;
  font-size: 28px;
  line-height: 1.15;
  font-weight: 500;
}
.card {
  border: 1px solid var(--line);
  border-radius: 10px;
  padding: 16px;
  background: var(--panel);
}
.card-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 10px;
}
.card-title {
  margin: 0 0 4px;
  font-size: 15px;
}
.card-foot {
  display: flex;
  justify-content: flex-end;
  margin-top: 12px;
}
.hint {
  color: var(--txt-3);
  font-size: 12px;
  margin: 0;
  max-width: 920px;
}
.caption {
  color: var(--txt-3);
  font-size: 12px;
}
.caption.warn {
  color: #b45309;
}
.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.field .label {
  font-size: 12px;
  color: var(--txt-2);
}
.field select,
.field input,
.field textarea,
.num {
  padding: 0 8px;
  border: 1px solid var(--line);
  border-radius: 6px;
  background: var(--panel-2);
  color: var(--txt);
  font: 12.5px/1.5 var(--font-ui);
}
.field select,
.field input,
.num {
  height: 30px;
}
.field textarea {
  padding: 8px;
  font-family: var(--font-mono);
  resize: vertical;
}
.num {
  width: 120px;
  font-family: var(--font-mono);
}
.pref-field {
  margin-top: 12px;
}
.pref-preview {
  display: inline-block;
  max-width: 520px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  vertical-align: bottom;
}
.row-actions {
  display: flex;
  gap: 6px;
}
.policy-meta {
  display: flex;
  align-items: center;
  gap: 10px;
  margin: 8px 0 12px;
}
.policy-groups {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.policy-group {
  border: 1px solid var(--line);
  border-radius: 8px;
  padding: 10px 12px 12px;
}
.policy-group legend {
  padding: 0 6px;
  color: var(--txt-2);
  font-size: 12px;
}
.policy-field {
  display: grid;
  grid-template-columns: 220px 1fr;
  gap: 12px;
  padding: 6px 0;
  align-items: start;
}
.policy-label {
  display: flex;
  flex-direction: column;
  gap: 2px;
  color: var(--txt);
  font-size: 13px;
}
.policy-control {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.policy-control input[type='checkbox'] {
  width: 16px;
  height: 16px;
}
.empty-box {
  padding: 12px 0;
}
.meta {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 14px;
  border: 1px solid var(--line);
  border-radius: 10px;
  background: var(--panel-2);
  color: var(--txt-3);
  font-size: 12px;
}
.meta strong {
  color: var(--txt);
  font-weight: 400;
}
.detail-block {
  margin-top: 16px;
  padding: 14px;
  border: 1px solid var(--line);
  border-radius: 10px;
}
.block-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
}
.block-head h4 {
  margin: 0;
  font-size: 14px;
}
.policy-summary {
  margin: 8px 0 14px;
  color: var(--txt-2);
  font-size: 12px;
  line-height: 1.7;
}
.override-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 10px;
}
.err {
  color: var(--sev, #b91c1c);
  font-size: 12px;
}
.notice {
  color: var(--ok, #047857);
  font-size: 12px;
}
.pager {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 12px;
}
.message-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-top: 16px;
}
.message {
  max-width: 88%;
  padding: 14px 16px;
  border: 1px solid var(--line);
  border-radius: 12px;
  background: var(--panel);
}
.message.user {
  align-self: flex-end;
  background: var(--active);
}
.message header {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  color: var(--txt-3);
  font-size: 11px;
}
.message header strong {
  font-weight: 500;
  color: var(--txt-2);
}
.message p {
  margin-top: 8px;
  white-space: pre-wrap;
  color: var(--txt);
  font-size: 13px;
  line-height: 1.7;
}
.empty {
  padding: 48px;
  text-align: center;
  color: var(--txt-3);
}
.mono {
  font-family: var(--font-mono);
}
</style>
