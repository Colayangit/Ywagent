<script setup lang="ts">
/* SQL 模板：只读查询模板的登记/编辑/启停/删除（M2-AG-06 前端）
 * 后端：core/api/v1/sql_templates.py；参数用行式构建器生成 JSON Schema，无需手写 JSON */
import { computed, onMounted, reactive, ref } from 'vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseInput from '@/components/ui/BaseInput.vue'
import BaseTable, { type TableColumn } from '@/components/ui/BaseTable.vue'
import ErrorState from '@/components/ui/ErrorState.vue'
import StatusTag from '@/components/ui/StatusTag.vue'
import {
  createSqlTemplate,
  deleteSqlTemplate,
  fetchDatasources,
  fetchSqlTemplates,
  updateSqlTemplate,
} from '@/api/endpoints'
import type { DatasourceDto, SqlTemplateBody, SqlTemplateDto } from '@/api/types'

const rows = ref<SqlTemplateDto[]>([])
const datasources = ref<DatasourceDto[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const statusFilter = ref<'' | 'DRAFT' | 'ENABLED' | 'DISABLED'>('')
const loading = ref(false)
const error = ref('')
const notice = ref('')

function message(e: unknown, fallback: string): string {
  return e instanceof Error ? e.message : fallback
}

async function load(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    const r = await fetchSqlTemplates(page.value, pageSize, statusFilter.value || undefined)
    rows.value = r.items
    total.value = r.total
  } catch (e) {
    error.value = message(e, 'SQL 模板加载失败')
  } finally {
    loading.value = false
  }
}

async function loadDatasources(): Promise<void> {
  try {
    const r = await fetchDatasources(1, 100)
    datasources.value = r.items
  } catch {
    datasources.value = []
  }
}
onMounted(async () => {
  await loadDatasources()
  await load()
})

function dsName(id: number): string {
  return datasources.value.find((d) => d.datasourceId === id)?.name ?? `#${id}`
}

function paramCount(row: SqlTemplateDto): number {
  const props = (row.paramsSchemaJson as { properties?: Record<string, unknown> })?.properties
  return props ? Object.keys(props).length : 0
}

function statusTone(status: string): 'ok' | 'warning' | 'neutral' {
  if (status === 'ENABLED') return 'ok'
  if (status === 'DRAFT') return 'warning'
  return 'neutral'
}

function statusText(status: string): string {
  return ({ DRAFT: '草稿', ENABLED: '已启用', DISABLED: '已停用' } as Record<string, string>)[status] ?? status
}

const columns: TableColumn[] = [
  { key: 'code', title: '模板编码', width: '170px', mono: true },
  { key: 'datasourceId', title: '数据源' },
  { key: 'params', title: '参数', width: '80px' },
  { key: 'maxRows', title: '行数上限', width: '90px' },
  { key: 'timeoutS', title: '超时', width: '70px' },
  { key: 'mask', title: '脱敏列', width: '150px' },
  { key: 'status', title: '状态', width: '90px' },
  { key: 'revision', title: '修订', width: '70px' },
  { key: 'actions', title: '操作', width: '250px' },
]

/* ---------- 新建 / 编辑 ---------- */
type ParamRow = { name: string; type: 'string' | 'number' | 'integer' | 'boolean'; required: boolean; default: string }

const editorOpen = ref(false)
const editing = ref<SqlTemplateDto | null>(null)
const saving = ref(false)
const formError = ref('')

const form = reactive({
  code: '',
  datasourceId: '',
  sqlText: 'SELECT * FROM your_table WHERE id = :id LIMIT 100',
  maxRows: '200',
  timeoutS: '10',
  maskColumns: '',
  status: 'DRAFT' as 'DRAFT' | 'ENABLED' | 'DISABLED',
})
const params = ref<ParamRow[]>([])

const isEdit = computed(() => editing.value !== null)
const tableSources = computed(() =>
  datasources.value.filter((d) => d.type === 'TABLE' && d.status === 'ACTIVE'),
)

function resetForm(): void {
  form.code = ''
  form.datasourceId = tableSources.value[0] ? String(tableSources.value[0].datasourceId) : ''
  form.sqlText = 'SELECT * FROM your_table WHERE id = :id LIMIT 100'
  form.maxRows = '200'
  form.timeoutS = '10'
  form.maskColumns = ''
  form.status = 'DRAFT'
  params.value = []
  formError.value = ''
}

function openCreate(): void {
  editing.value = null
  resetForm()
  notice.value = ''
  editorOpen.value = true
}

function openEdit(row: SqlTemplateDto): void {
  editing.value = row
  form.code = row.code
  form.datasourceId = String(row.datasourceId)
  form.sqlText = row.sqlText
  form.maxRows = String(row.maxRows)
  form.timeoutS = String(row.timeoutS)
  form.maskColumns = (row.maskColumnsJson ?? []).join(', ')
  form.status = row.status
  params.value = schemaToRows(row.paramsSchemaJson)
  formError.value = ''
  editorOpen.value = true
}

function schemaToRows(schema: Record<string, unknown>): ParamRow[] {
  const props = (schema?.properties as Record<string, { type?: string; default?: unknown }>) ?? {}
  const required = new Set((schema?.required as string[]) ?? [])
  return Object.entries(props).map(([name, def]) => ({
    name,
    type: (['string', 'number', 'integer', 'boolean'].includes(String(def?.type))
      ? def.type
      : 'string') as ParamRow['type'],
    required: required.has(name),
    default: def?.default === undefined || def.default === null ? '' : String(def.default),
  }))
}

function buildSchema(): Record<string, unknown> {
  const properties: Record<string, Record<string, unknown>> = {}
  const required: string[] = []
  for (const p of params.value) {
    const name = p.name.trim()
    if (!name) continue
    const def: Record<string, unknown> = { type: p.type }
    if (p.default !== '') {
      if (p.type === 'number' || p.type === 'integer') {
        const n = Number(p.default)
        def.default = Number.isFinite(n) ? n : p.default
      } else if (p.type === 'boolean') {
        def.default = p.default === 'true'
      } else {
        def.default = p.default
      }
    }
    properties[name] = def
    if (p.required) required.push(name)
  }
  const schema: Record<string, unknown> = { type: 'object', properties }
  if (required.length > 0) schema.required = required
  return schema
}

function addParam(): void {
  params.value.push({ name: '', type: 'string', required: false, default: '' })
}

function removeParam(index: number): void {
  params.value.splice(index, 1)
}

function validate(): string {
  if (!form.code.trim()) return '请填写模板编码'
  if (!/^[A-Za-z][A-Za-z0-9_-]{0,63}$/.test(form.code.trim())) {
    return '模板编码需以字母开头，仅含字母、数字、下划线或短横线（最长 64）'
  }
  if (!form.datasourceId) return '请选择数据源（仅 TABLE 类型）'
  if (!form.sqlText.trim()) return '请填写 SQL'
  if (params.value.some((p) => !p.name.trim())) return '参数名不能为空'
  const names = params.value.map((p) => p.name.trim()).filter(Boolean)
  if (new Set(names).size !== names.length) return '参数名不能重复'
  const maxRows = Number(form.maxRows)
  if (!Number.isInteger(maxRows) || maxRows < 1 || maxRows > 1000) return '行数上限需为 1~1000 的整数'
  const timeout = Number(form.timeoutS)
  if (!Number.isInteger(timeout) || timeout < 1 || timeout > 60) return '超时需为 1~60 秒'
  return ''
}

async function save(): Promise<void> {
  formError.value = validate()
  if (formError.value) return
  saving.value = true
  try {
    const common = {
      datasourceId: Number(form.datasourceId),
      sqlText: form.sqlText,
      paramsSchemaJson: buildSchema(),
      maxRows: Number(form.maxRows),
      timeoutS: Number(form.timeoutS),
      maskColumnsJson: form.maskColumns.split(/[,，\s]+/).map((s) => s.trim()).filter(Boolean),
      status: form.status,
    }
    if (editing.value) {
      await updateSqlTemplate(editing.value.code, {
        ...common,
        expectedRevision: editing.value.revision,
      })
      notice.value = `已更新模板「${editing.value.code}」`
    } else {
      const body: SqlTemplateBody = { code: form.code.trim(), ...common }
      await createSqlTemplate(body)
      notice.value = `已创建模板「${body.code}」`
    }
    editorOpen.value = false
    await load()
  } catch (e) {
    const msg = message(e, '保存失败')
    formError.value = /409/.test(msg) || /revision/i.test(msg) ? '模板已被他人修改，请关闭后刷新再试' : msg
  } finally {
    saving.value = false
  }
}

/* ---------- 行内操作 ---------- */
async function setStatus(row: SqlTemplateDto, status: SqlTemplateDto['status']): Promise<void> {
  error.value = ''
  try {
    await updateSqlTemplate(row.code, { status, expectedRevision: row.revision })
    notice.value = `模板「${row.code}」已${statusText(status)}`
    await load()
  } catch (e) {
    error.value = message(e, '状态更新失败')
  }
}

async function remove(row: SqlTemplateDto): Promise<void> {
  if (!window.confirm(`确认删除模板「${row.code}」？删除后智能体将无法再调用该模板。`)) return
  error.value = ''
  try {
    await deleteSqlTemplate(row.code)
    notice.value = `已删除模板「${row.code}」`
    await load()
  } catch (e) {
    error.value = message(e, '删除失败')
  }
}

async function changeFilter(): Promise<void> {
  page.value = 1
  await load()
}
</script>

<template>
  <div class="page">
    <header class="head">
      <div>
        <p class="kicker">GENERAL / SQL TEMPLATE</p>
        <h1>SQL 模板</h1>
        <p>为智能体提供受控的只读查询：命名占位符 + 行数/超时上限 + 脱敏列，全部表单化维护。</p>
      </div>
      <div class="toolbar">
        <label class="select-field select-field--inline">
          <span>状态</span>
          <select v-model="statusFilter" @change="changeFilter">
            <option value="">全部</option>
            <option value="DRAFT">草稿</option>
            <option value="ENABLED">已启用</option>
            <option value="DISABLED">已停用</option>
          </select>
        </label>
        <BaseButton @click="load">刷新</BaseButton>
        <BaseButton type="primary" @click="openCreate">新建模板</BaseButton>
      </div>
    </header>

    <p v-if="notice" class="notice">{{ notice }}</p>
    <ErrorState v-if="error" :text="error" @retry="load" />

    <BaseTable :columns="columns" :rows="rows" row-key="templateId" :loading="loading">
      <template #cell-datasourceId="{ row }">{{ dsName((row as SqlTemplateDto).datasourceId) }}</template>
      <template #cell-params="{ row }">{{ paramCount(row as SqlTemplateDto) }}</template>
      <template #cell-maxRows="{ row }"><span class="mono">{{ (row as SqlTemplateDto).maxRows }}</span></template>
      <template #cell-timeoutS="{ row }"><span class="mono">{{ (row as SqlTemplateDto).timeoutS }}s</span></template>
      <template #cell-mask="{ row }">
        {{ ((row as SqlTemplateDto).maskColumnsJson ?? []).join(', ') || '—' }}
      </template>
      <template #cell-status="{ row }">
        <StatusTag :tone="statusTone((row as SqlTemplateDto).status)" :text="statusText((row as SqlTemplateDto).status)" />
      </template>
      <template #cell-revision="{ row }"><span class="mono">{{ (row as SqlTemplateDto).revision }}</span></template>
      <template #cell-actions="{ row }">
        <div class="actions">
          <BaseButton @click.stop="openEdit(row as SqlTemplateDto)">编辑</BaseButton>
          <BaseButton
            v-if="(row as SqlTemplateDto).status !== 'ENABLED'"
            @click.stop="setStatus(row as SqlTemplateDto, 'ENABLED')"
          >启用</BaseButton>
          <BaseButton
            v-else
            @click.stop="setStatus(row as SqlTemplateDto, 'DISABLED')"
          >停用</BaseButton>
          <BaseButton type="danger" @click.stop="remove(row as SqlTemplateDto)">删除</BaseButton>
        </div>
      </template>
      <template #empty>
        暂无 SQL 模板。点击「新建模板」登记第一条只读查询。
      </template>
    </BaseTable>

    <div class="pager">
      <span class="muted">共 {{ total }} 条 · 第 {{ page }} 页</span>
      <div class="toolbar">
        <BaseButton :disabled="page <= 1" @click="page -= 1; load()">上一页</BaseButton>
        <BaseButton :disabled="page * pageSize >= total" @click="page += 1; load()">下一页</BaseButton>
      </div>
    </div>

    <!-- 新建 / 编辑模板 -->
    <BaseDrawer v-model:open="editorOpen" :title="isEdit ? `编辑模板 · ${form.code}` : '新建 SQL 模板'" :width="760">
      <div class="form">
        <div class="grid-2">
          <BaseInput v-model="form.code" label="模板编码" placeholder="service_ports" :disabled="isEdit" />
          <label class="select-field">
            <span>数据源（TABLE）</span>
            <select v-model="form.datasourceId">
              <option v-if="tableSources.length === 0" value="">暂无可用 TABLE 数据源</option>
              <option v-for="d in tableSources" :key="d.datasourceId" :value="String(d.datasourceId)">
                {{ d.name }}（#{{ d.datasourceId }}）
              </option>
            </select>
          </label>
        </div>

        <label class="text-field">
          <span>SQL（只读单条 SELECT，命名占位符用 :参数名）</span>
          <textarea v-model="form.sqlText" rows="7" spellcheck="false" />
        </label>
        <p class="hint">
          例：<code>SELECT host, port FROM service WHERE env = :env LIMIT 100</code>；
          每个占位符都必须在下方参数中声明，保存时由后端做 SQL 与 Schema 联合校验。
        </p>

        <fieldset class="params">
          <legend>查询参数</legend>
          <p v-if="params.length === 0" class="hint">无参数。若 SQL 含 <code>:name</code> 占位符，请在此声明同名参数。</p>
          <div v-for="(p, index) in params" :key="index" class="param-row">
            <BaseInput v-model="p.name" label="参数名" placeholder="env" />
            <label class="select-field">
              <span>类型</span>
              <select v-model="p.type">
                <option value="string">字符串</option>
                <option value="number">数字</option>
                <option value="integer">整数</option>
                <option value="boolean">布尔</option>
              </select>
            </label>
            <BaseInput v-model="p.default" label="默认值（可选）" placeholder="留空表示必填" />
            <label class="check-row">
              <input v-model="p.required" type="checkbox" />
              <span>必填</span>
            </label>
            <BaseButton type="danger" @click="removeParam(index)">移除</BaseButton>
          </div>
          <BaseButton @click="addParam">添加参数</BaseButton>
        </fieldset>

        <div class="grid-3">
          <BaseInput v-model="form.maxRows" label="行数上限（1~1000）" placeholder="200" />
          <BaseInput v-model="form.timeoutS" label="超时（1~60 秒）" placeholder="10" />
          <label class="select-field">
            <span>状态</span>
            <select v-model="form.status">
              <option value="DRAFT">草稿</option>
              <option value="ENABLED">已启用</option>
              <option value="DISABLED">已停用</option>
            </select>
          </label>
        </div>

        <BaseInput
          v-model="form.maskColumns"
          label="脱敏列（逗号分隔，列名不区分大小写）"
          placeholder="password, token"
        />

        <p v-if="formError" class="error-text">{{ formError }}</p>
      </div>
      <template #footer>
        <BaseButton @click="editorOpen = false">取消</BaseButton>
        <BaseButton type="primary" :loading="saving" @click="save">
          {{ isEdit ? '保存修改' : '创建模板' }}
        </BaseButton>
      </template>
    </BaseDrawer>
  </div>
</template>

<style scoped>
.page { display: flex; flex-direction: column; gap: 16px; padding: 28px 32px 32px; min-height: 100%; }
.head { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; flex-wrap: wrap; }
.head h1 { font-size: 28px; line-height: 1.15; font-weight: 500; color: var(--txt); }
.head p { margin-top: 6px; font-size: 12.5px; color: var(--txt-2); max-width: 720px; }
.kicker { margin: 0 0 6px; font-size: 11px; letter-spacing: 0.12em; color: var(--txt-3); }
.toolbar { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.actions { display: flex; gap: 6px; flex-wrap: wrap; }
.muted { font-size: 12px; color: var(--txt-3); }
.notice { color: var(--warn); font-size: 12px; }
.pager { display: flex; align-items: center; justify-content: space-between; }
.form { display: flex; flex-direction: column; gap: 14px; }
.grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.grid-3 { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; }
.select-field { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--txt-2); }
.select-field select { height: 30px; padding: 0 8px; border-radius: 6px; border: 1px solid var(--line); background: var(--panel-2); color: var(--txt); font-size: 12.5px; }
.select-field--inline { flex-direction: row; align-items: center; gap: 8px; }
.select-field--inline select { width: 110px; }
.text-field { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--txt-2); }
.text-field textarea { padding: 10px 12px; border-radius: 8px; border: 1px solid var(--line); background: var(--panel-2); color: var(--txt); font-family: var(--font-mono); font-size: 12.5px; line-height: 1.55; resize: vertical; }
.hint { font-size: 11.5px; color: var(--txt-3); line-height: 1.55; }
.hint code { font-family: var(--font-mono); color: var(--txt-2); }
.params { display: flex; flex-direction: column; gap: 10px; border: 1px solid var(--line); border-radius: 10px; padding: 12px 14px; }
.params legend { padding: 0 6px; font-size: 12px; color: var(--txt-2); }
.param-row { display: grid; grid-template-columns: 1fr 130px 1fr 70px auto; gap: 10px; align-items: end; }
.check-row { display: flex; align-items: center; gap: 6px; font-size: 12.5px; color: var(--txt); padding-bottom: 8px; }
.error-text { font-size: 12px; color: var(--danger, #b91c1c); }
.mono { font-family: var(--font-mono); }
</style>
