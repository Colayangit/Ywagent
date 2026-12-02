<script setup lang="ts">
/* M1-FE-03 · 工单页：列表 + 详情抽屉 + 状态操作（POST /tickets/{id}/status）+ 追加（POST /tickets/{id}/append）
 * 冲突 COMMON-1409 → ErrorState「他人已更新，请刷新后重试」 */
import { computed, onMounted, ref } from 'vue'
import ListPageTemplate from '@/views/templates/ListPageTemplate.vue'
import BaseTable, { type TableColumn } from '@/components/ui/BaseTable.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseInput from '@/components/ui/BaseInput.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import StatusTag from '@/components/ui/StatusTag.vue'
import EmptyState from '@/components/ui/EmptyState.vue'
import ErrorState from '@/components/ui/ErrorState.vue'
import { ApiClientError } from '@/api/client'
import type { TicketDto } from '@/api/types'
import { useTicketStore } from '@/stores/ticket'

const store = useTicketStore()

const incidentFilter = ref('')
const statusFilter = ref('')
const page = ref(1)
const pageSize = 20

const filteredRows = computed(() =>
  store.tickets.filter((t) => !statusFilter.value || t.status === statusFilter.value),
)

const selected = ref<TicketDto | null>(null)
const drawerOpen = ref(false)
const toStatus = ref('')
const appendContent = ref('')
const acting = ref(false)
const actionError = ref('')
const conflict = ref(false)

const STATUS_TEXT: Record<string, string> = {
  PROCESSING: '处理中',
  DONE: '已完成',
  CANCELED: '已取消',
  EXTERNAL_OPEN: '外部开通',
  EXTERNAL_CLOSED: '外部关闭',
}
const RECONCILE_TEXT: Record<string, string> = {
  NA: '—',
  MATCHED: '已对账',
  MISMATCH: '不一致',
}

const TRANSITIONS: Record<string, string[]> = {
  PROCESSING: ['DONE', 'CANCELED'],
  EXTERNAL_OPEN: ['EXTERNAL_CLOSED'],
}
const STATUS_OPTIONS = [
  { value: '', label: '全部状态' },
  { value: 'PROCESSING', label: '处理中' },
  { value: 'DONE', label: '已完成' },
  { value: 'EXTERNAL_OPEN', label: '外部开通' },
  { value: 'EXTERNAL_CLOSED', label: '外部关闭' },
]

function statusTone(s: string): 'ok' | 'warning' | 'critical' | 'neutral' {
  if (['DONE', 'EXTERNAL_CLOSED', 'MATCHED'].includes(s)) return 'ok'
  if (['PROCESSING', 'EXTERNAL_OPEN'].includes(s)) return 'warning'
  if (s === 'MISMATCH') return 'critical'
  return 'neutral'
}

function typeText(t: string): string {
  return { MAIN: '主单', EXTERNAL: '外部单', APPEND: '追加记录' }[t] ?? t
}

function load(): void {
  void store.load(incidentFilter.value || undefined)
}
onMounted(load)

function openDrawer(row: unknown): void {
  selected.value = row as TicketDto
  toStatus.value = ''
  appendContent.value = ''
  actionError.value = ''
  conflict.value = false
  drawerOpen.value = true
}

/** 冲突后：重新拉取单条，刷新 expectedRevision */
async function reloadAfterConflict(): Promise<void> {
  if (!selected.value) return
  acting.value = true
  try {
    await store.refreshOne(selected.value.id)
    const fresh = store.tickets.find((t) => t.id === selected.value?.id)
    if (fresh) selected.value = fresh
    conflict.value = false
  } finally {
    acting.value = false
  }
}

async function submitStatus(): Promise<void> {
  if (!selected.value || !toStatus.value) return
  acting.value = true
  actionError.value = ''
  conflict.value = false
  try {
    await store.changeStatus(selected.value.id, {
      to: toStatus.value,
      expectedRevision: selected.value.expectedRevision,
    })
    await store.refreshOne(selected.value.id)
    const fresh = store.tickets.find((t) => t.id === selected.value?.id)
    if (fresh) selected.value = fresh
    toStatus.value = ''
  } catch (e) {
    if (e instanceof ApiClientError && e.code === 'COMMON-1409') conflict.value = true
    else actionError.value = e instanceof Error ? e.message : '状态变更失败'
  } finally {
    acting.value = false
  }
}

async function submitAppend(): Promise<void> {
  if (!selected.value || !appendContent.value) return
  acting.value = true
  actionError.value = ''
  conflict.value = false
  try {
    await store.append(selected.value.id, {
      content: appendContent.value,
      expectedRevision: selected.value.expectedRevision,
    })
    await store.refreshOne(selected.value.id)
    const fresh = store.tickets.find((t) => t.id === selected.value?.id)
    if (fresh) selected.value = fresh
    appendContent.value = ''
  } catch (e) {
    if (e instanceof ApiClientError && e.code === 'COMMON-1409') conflict.value = true
    else actionError.value = e instanceof Error ? e.message : '追加失败'
  } finally {
    acting.value = false
  }
}

const columns: TableColumn[] = [
  { key: 'no', title: '单号', width: '200px', mono: true },
  { key: 'type', title: '类型', width: '100px' },
  { key: 'system', title: '系统', width: '140px' },
  { key: 'status', title: '状态', width: '130px' },
  { key: 'reconcileStatus', title: '对账', width: '110px' },
  { key: 'incidentNo', title: '关联事件', width: '200px', mono: true },
  { key: 'updatedAt', title: '更新时间', width: '170px', mono: true },
]
</script>

<template>
  <ListPageTemplate
    v-model:page="page"
    title="工单列表"
    :total="store.total"
    :page-size="pageSize"
    :loading="store.loading"
    @update:page="load"
  >
    <template #filters>
      <BaseInput
        v-model="incidentFilter"
        placeholder="按事件编号 / 单号过滤，回车加载"
        style="width: 240px"
        @change="load"
      />
      <select v-model="statusFilter" class="filter-select" aria-label="状态筛选">
        <option v-for="o in STATUS_OPTIONS" :key="o.value" :value="o.value">{{ o.label }}</option>
      </select>
      <BaseButton @click="load">刷新</BaseButton>
    </template>

    <ErrorState v-if="store.error" :text="store.error" @retry="load" />
    <BaseTable
      v-else
      :columns="columns"
      :rows="filteredRows"
      row-key="id"
      :loading="store.loading"
      class="clickable"
      @row-click="openDrawer"
    >
      <template #cell-type="{ value }">{{ typeText(String(value)) }}</template>
      <template #cell-status="{ value }">
        <StatusTag :tone="statusTone(String(value))" :text="STATUS_TEXT[String(value)] ?? String(value)" />
      </template>
      <template #cell-reconcileStatus="{ value }">
        <StatusTag :tone="statusTone(String(value))" :text="RECONCILE_TEXT[String(value)] ?? String(value)" />
      </template>
      <template #empty>
        <EmptyState text="无匹配工单" hint="调整过滤条件后重试" />
      </template>
    </BaseTable>

    <BaseDrawer v-model:open="drawerOpen" :title="`工单详情 · ${selected?.no ?? ''}`" :width="460">
      <template v-if="conflict">
        <ErrorState
          text="他人已更新，请刷新后重试"
          detail="操作遇到修订冲突（COMMON-1409），重新加载后将获取最新修订号"
          :retrying="acting"
          retry-text="重新加载"
          @retry="reloadAfterConflict"
        />
      </template>
      <div v-else-if="selected" class="t-detail">
        <div class="t-grid">
          <div class="t-item"><b>类型</b>{{ typeText(selected.type) }}</div>
          <div class="t-item"><b>系统</b>{{ selected.system }}</div>
          <div class="t-item"><b>状态</b><StatusTag :tone="statusTone(selected.status)" :text="STATUS_TEXT[selected.status] ?? selected.status" /></div>
          <div class="t-item"><b>对账</b><StatusTag :tone="statusTone(selected.reconcileStatus)" :text="RECONCILE_TEXT[selected.reconcileStatus] ?? selected.reconcileStatus" /></div>
          <div class="t-item"><b>关联事件</b><span class="mono">{{ selected.incidentNo }}</span></div>
          <div class="t-item"><b>修订号</b><span class="mono">rev {{ selected.expectedRevision }}</span></div>
        </div>
        <p class="t-note">{{ selected.note }}</p>

        <div class="t-sec">状态变更</div>
        <div class="t-row">
          <select v-model="toStatus" class="filter-select">
            <option value="">选择目标状态</option>
            <option v-for="s in TRANSITIONS[selected.status] ?? []" :key="s" :value="s">
              {{ STATUS_TEXT[s] ?? s }}
            </option>
          </select>
          <BaseButton type="primary" :loading="acting" :disabled="!toStatus" @click="submitStatus">提交变更</BaseButton>
        </div>

        <div class="t-sec">追加记录</div>
        <textarea v-model="appendContent" class="t-append" rows="3" placeholder="追加处理记录，将回填至工单" />
        <BaseButton type="primary" :loading="acting" :disabled="!appendContent" @click="submitAppend">提交追加</BaseButton>

        <p v-if="actionError" class="t-error">{{ actionError }}</p>
      </div>
    </BaseDrawer>
  </ListPageTemplate>
</template>

<style scoped>
.filter-select {
  height: 30px;
  padding: 0 10px;
  border-radius: 6px;
  border: 1px solid var(--line);
  background: var(--panel-2);
  color: var(--txt);
  font-size: 12.5px;
  cursor: pointer;
  transition: border-color 150ms ease;
}
.filter-select:hover {
  border-color: var(--line-hi);
}
.filter-select:focus-visible {
  outline: 2px solid var(--focus);
  outline-offset: 1px;
}
.clickable :deep(tbody tr) {
  cursor: pointer;
}
.t-detail {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.t-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}
.t-item {
  font-size: 12.5px;
  color: var(--txt);
  display: flex;
  align-items: center;
  gap: 8px;
}
.t-item b {
  font-weight: 400;
  color: var(--txt-3);
}
.t-note {
  font-size: 12px;
  color: var(--txt-2);
  line-height: 1.7;
  border-left: 2px solid var(--line-hi);
  padding-left: 10px;
}
.t-sec {
  font-size: 12px;
  color: var(--txt-3);
  border-top: 1px solid var(--line);
  padding-top: 10px;
}
.t-row {
  display: flex;
  gap: 8px;
  align-items: center;
}
.t-row .filter-select {
  flex: 1;
}
.t-append {
  padding: 8px 10px;
  border-radius: 6px;
  border: 1px solid var(--line);
  background: var(--panel-2);
  color: var(--txt);
  font-size: 12.5px;
  line-height: 1.6;
  resize: vertical;
}
.t-append::placeholder {
  color: var(--txt-3);
}
.t-append:focus {
  outline: 2px solid var(--focus);
  outline-offset: 1px;
}
.t-error {
  font-size: 12px;
  color: var(--sev);
}
</style>
