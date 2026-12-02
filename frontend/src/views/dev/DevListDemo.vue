<script setup lang="ts">
/* demo：列表页模板示例（演示数据） */
import { computed, ref } from 'vue'
import ListPageTemplate from '@/views/templates/ListPageTemplate.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseInput from '@/components/ui/BaseInput.vue'
import BaseTable, { type TableColumn } from '@/components/ui/BaseTable.vue'
import StatusTag from '@/components/ui/StatusTag.vue'
import EmptyState from '@/components/ui/EmptyState.vue'

/* 以下为演示数据（demo），非真实接口返回 */
interface DemoIncidentRow {
  id: string
  bizNo: string
  title: string
  severity: 'critical' | 'warning' | 'ok' | 'neutral'
  severityText: string
  status: string
  occurredAt: string
}

const keyword = ref('')
const page = ref(1)
const pageSize = 10
const allRows: DemoIncidentRow[] = [
  { id: '1', bizNo: 'INC-20261130-000143', title: '订单数据库连接压力', severity: 'critical', severityText: 'HIGH', status: 'RECOVERING', occurredAt: '2026-11-30 22:00:14' },
  { id: '2', bizNo: 'INC-20261130-000140', title: '支付网关超时簇', severity: 'warning', severityText: 'MEDIUM', status: 'CONFIRMED', occurredAt: '2026-11-30 20:41:02' },
  { id: '3', bizNo: 'INC-20261130-000138', title: '库存服务慢查询', severity: 'warning', severityText: 'MEDIUM', status: 'AUTO_CLOSED', occurredAt: '2026-11-30 18:22:51' },
  { id: '4', bizNo: 'INC-20261130-000131', title: '采集探针心跳缺失', severity: 'neutral', severityText: 'LOW', status: 'AUTO_CLOSED', occurredAt: '2026-11-30 14:05:37' },
  { id: '5', bizNo: 'INC-20261129-000127', title: 'Redis 主从切换抖动', severity: 'ok', severityText: 'RECOVERED', status: 'CLOSED', occurredAt: '2026-11-29 23:12:08' },
  { id: '6', bizNo: 'INC-20261129-000119', title: '网关证书即将过期', severity: 'warning', severityText: 'MEDIUM', status: 'PROCESSING', occurredAt: '2026-11-29 16:44:20' },
  { id: '7', bizNo: 'INC-20261129-000111', title: '核心库磁盘水位越限', severity: 'critical', severityText: 'HIGH', status: 'CLOSED', occurredAt: '2026-11-29 09:30:00' },
  { id: '8', bizNo: 'INC-20261128-000104', title: '日志管道积压', severity: 'neutral', severityText: 'LOW', status: 'CLOSED', occurredAt: '2026-11-28 21:08:44' },
  { id: '9', bizNo: 'INC-20261128-000098', title: '外部 EMS 对账延迟', severity: 'warning', severityText: 'MEDIUM', status: 'CLOSED', occurredAt: '2026-11-28 15:37:12' },
  { id: '10', bizNo: 'INC-20261128-000091', title: '容器节点 NotReady', severity: 'critical', severityText: 'HIGH', status: 'CLOSED', occurredAt: '2026-11-28 08:15:05' },
  { id: '11', bizNo: 'INC-20261127-000087', title: '消息队列消费滞后', severity: 'warning', severityText: 'MEDIUM', status: 'CLOSED', occurredAt: '2026-11-27 19:52:33' },
  { id: '12', bizNo: 'INC-20261127-000080', title: '备份任务失败', severity: 'neutral', severityText: 'LOW', status: 'CLOSED', occurredAt: '2026-11-27 03:20:41' },
]

const columns: TableColumn[] = [
  { key: 'bizNo', title: '事件编号', width: '190px', mono: true },
  { key: 'title', title: '标题' },
  { key: 'severity', title: '严重度', width: '130px' },
  { key: 'status', title: '状态', width: '140px' },
  { key: 'occurredAt', title: '触发时间', width: '170px', mono: true },
]

const filtered = computed(() =>
  allRows.filter((r) => !keyword.value || r.title.includes(keyword.value) || r.bizNo.includes(keyword.value)),
)
const rows = computed(() => filtered.value.slice((page.value - 1) * pageSize, page.value * pageSize))

function asRow(row: unknown): DemoIncidentRow {
  return row as DemoIncidentRow
}
</script>

<template>
  <ListPageTemplate
    v-model:page="page"
    title="事件列表（demo）"
    :total="filtered.length"
    :page-size="pageSize"
  >
    <template #filters>
      <BaseInput v-model="keyword" placeholder="按编号 / 标题搜索" style="width: 240px" />
      <BaseButton>时间范围：近 7 天</BaseButton>
      <BaseButton>环境：生产</BaseButton>
    </template>
    <BaseTable :columns="columns" :rows="rows" row-key="id">
      <template #cell-severity="{ row }">
        <StatusTag :tone="asRow(row).severity" :text="asRow(row).severityText" />
      </template>
      <template #empty>
        <EmptyState text="无匹配事件" hint="调整筛选条件后重试" />
      </template>
    </BaseTable>
  </ListPageTemplate>
</template>
