<script setup lang="ts">
/* M1-FE-01 · 事件列表页：状态/业务筛选 + 分页表格 + 行点击进详情
 * 数据：incident store（VITE_USE_MOCK=false 时对接 GET /api/v1/incidents） */
import { onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import ListPageTemplate from '@/views/templates/ListPageTemplate.vue'
import BaseTable, { type TableColumn } from '@/components/ui/BaseTable.vue'
import BaseInput from '@/components/ui/BaseInput.vue'
import StatusTag from '@/components/ui/StatusTag.vue'
import EmptyState from '@/components/ui/EmptyState.vue'
import ErrorState from '@/components/ui/ErrorState.vue'
import { INCIDENT_STATUS_LABELS, SEVERITY_LABELS, labelOf } from '@/utils/labels'
import type { IncidentListItem, IncidentSeverity } from '@/api/types'
import { useIncidentStore } from '@/stores/incident'

const router = useRouter()
const incident = useIncidentStore()

const page = ref(1)
const pageSize = 20
const statusFilter = ref('')
const businessFilter = ref('')

const STATUS_OPTIONS = [
  { value: '', label: '全部状态' },
  { value: 'PROCESSING', label: '处理中' },
  { value: 'RECOVERING', label: '回落确认中' },
  { value: 'CONFIRMED_RECOVERY', label: '已确认恢复' },
  { value: 'AUTO_CLOSED', label: '自动关闭' },
  { value: 'CLOSED', label: '已关闭' },
]
const BUSINESS_OPTIONS = [
  { value: '', label: '全部业务' },
  { value: '交易域', label: '交易域' },
  { value: '库存域', label: '库存域' },
  { value: '平台域', label: '平台域' },
]

function severityTone(s: IncidentSeverity): 'critical' | 'warning' | 'ok' | 'neutral' {
  if (s === 'CRITICAL' || s === 'HIGH') return 'critical'
  if (s === 'MEDIUM') return 'warning'
  return 'neutral'
}
function statusTone(s: string): 'ok' | 'warning' | 'critical' | 'neutral' {
  if (['CLOSED', 'AUTO_CLOSED', 'CONFIRMED_RECOVERY'].includes(s)) return 'ok'
  if (['RECOVERING', 'PROCESSING'].includes(s)) return 'warning'
  return 'neutral'
}

function load(): void {
  void incident.loadList({
    status: statusFilter.value || undefined,
    business: businessFilter.value || undefined,
    page: page.value,
    pageSize,
  })
}

onMounted(load)
watch([statusFilter, businessFilter], () => {
  page.value = 1
  load()
})

const columns: TableColumn[] = [
  { key: 'bizNo', title: '事件编号', width: '200px', mono: true },
  { key: 'title', title: '标题' },
  { key: 'severity', title: '严重度', width: '120px' },
  { key: 'status', title: '状态', width: '150px' },
  { key: 'business', title: '业务', width: '110px' },
  { key: 'asset', title: '资产', width: '160px', mono: true },
  { key: 'occurredAt', title: '触发时间', width: '170px', mono: true },
]

function openDetail(row: unknown): void {
  const it = row as IncidentListItem
  void router.push(`/incidents/${it.bizNo}`)
}
</script>

<template>
  <ListPageTemplate
    v-model:page="page"
    title="事件列表"
    :total="incident.list?.total ?? 0"
    :page-size="pageSize"
    :loading="incident.loading"
    @update:page="load"
  >
    <template #filters>
      <select v-model="statusFilter" class="filter-select" aria-label="状态筛选">
        <option v-for="o in STATUS_OPTIONS" :key="o.value" :value="o.value">{{ o.label }}</option>
      </select>
      <select v-model="businessFilter" class="filter-select" aria-label="业务筛选">
        <option v-for="o in BUSINESS_OPTIONS" :key="o.value" :value="o.value">{{ o.label }}</option>
      </select>
    </template>

    <ErrorState v-if="incident.error" :text="incident.error" @retry="load" />
    <BaseTable
      v-else
      :columns="columns"
      :rows="incident.list?.items ?? []"
      row-key="id"
      :loading="incident.loading"
      class="clickable"
      @row-click="openDetail"
    >
      <template #cell-severity="{ row }">
        <StatusTag :tone="severityTone((row as IncidentListItem).severity)" :text="labelOf(SEVERITY_LABELS, (row as IncidentListItem).severity)" />
      </template>
      <template #cell-status="{ row }">
        <StatusTag :tone="statusTone((row as IncidentListItem).status)" :text="labelOf(INCIDENT_STATUS_LABELS, (row as IncidentListItem).status)" />
      </template>
      <template #empty>
        <EmptyState text="无匹配事件" hint="调整筛选条件后重试" />
      </template>
    </BaseTable>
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
</style>
