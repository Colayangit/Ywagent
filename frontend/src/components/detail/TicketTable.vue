<script setup lang="ts">
/* 工单表 */
import type { TicketRow } from '@/api/types'

const props = defineProps<{ rows: TicketRow[] }>()
</script>

<template>
  <table>
    <thead>
      <tr><th>类型</th><th>单号</th><th>系统</th><th>状态</th><th>对账</th><th>说明</th></tr>
    </thead>
    <tbody>
      <tr v-for="r in props.rows" :key="r.no">
        <td>{{ r.type }}</td>
        <td class="mono">{{ r.no }}</td>
        <td>{{ r.system }}</td>
        <td><span class="pill" :class="r.status.tone"><span class="dot" :class="r.status.tone" />{{ r.status.text }}</span></td>
        <td><span class="pill" :class="r.reconcile.tone"><span class="dot" :class="r.reconcile.tone" />{{ r.reconcile.text }}</span></td>
        <td class="note">{{ r.note }}</td>
      </tr>
    </tbody>
  </table>
</template>

<style scoped>
table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12.5px;
}
th {
  font-size: 12px;
  font-weight: 400;
  color: var(--txt-3);
  text-align: left;
  padding: 6px 10px;
  border-bottom: 1px solid var(--line);
}
td {
  padding: 7px 10px;
  border-bottom: 1px solid var(--line);
  color: var(--txt);
}
td.mono {
  color: var(--txt-2);
}
tr:last-child td {
  border-bottom: none;
}
tbody tr:hover td {
  background: var(--panel);
}
.note {
  color: var(--txt-2);
}
</style>
