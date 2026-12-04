<script setup lang="ts">
/* BaseTable：深色表格 —— 行 hover、空态插槽、列定义式 */
export interface TableColumn {
  key: string
  title: string
  width?: string
  align?: 'left' | 'center' | 'right'
  mono?: boolean
}

withDefaults(
  defineProps<{
    columns: TableColumn[]
    rows: unknown[]
    rowKey?: string
    loading?: boolean
  }>(),
  { rowKey: 'id', loading: false },
)

const emit = defineEmits<{ 'row-click': [row: unknown] }>()

function cell(row: unknown, key: string): unknown {
  return (row as Record<string, unknown>)[key]
}
</script>

<template>
  <div class="ui-table-wrap">
    <table class="ui-table">
      <thead>
        <tr>
          <th
            v-for="col in columns"
            :key="col.key"
            :style="{ width: col.width, textAlign: col.align ?? 'left' }"
          >
            {{ col.title }}
          </th>
        </tr>
      </thead>
      <tbody>
        <tr v-if="loading">
          <td :colspan="columns.length" class="ui-table__empty">加载中…</td>
        </tr>
        <template v-else-if="rows.length > 0">
          <tr v-for="row in rows" :key="String(cell(row, rowKey))" class="ui-table__row" @click="emit('row-click', row)">
            <td
              v-for="col in columns"
              :key="col.key"
              :class="{ mono: col.mono }"
              :style="{ textAlign: col.align ?? 'left' }"
            >
              <slot :name="`cell-${col.key}`" :row="row" :value="cell(row, col.key)">
                {{ cell(row, col.key) }}
              </slot>
            </td>
          </tr>
        </template>
        <tr v-else>
          <td :colspan="columns.length" class="ui-table__empty">
            <slot name="empty">暂无数据</slot>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

<style scoped>
.ui-table-wrap {
  border: 1px solid var(--line);
  border-radius: 12px;
  overflow: auto;
  background: var(--panel);
}
.ui-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12.5px;
}
.ui-table th {
  text-align: left;
  font-weight: 500;
  font-size: 12px;
  color: var(--txt-2);
  background: var(--panel-2);
  padding: 10px 14px;
  border-bottom: 1px solid var(--line);
  white-space: nowrap;
  position: sticky;
  top: 0;
}
.ui-table td {
  padding: 10px 14px;
  border-bottom: 1px solid var(--line);
  color: var(--txt);
}
.ui-table tbody tr:last-child td {
  border-bottom: none;
}
.ui-table__row {
  cursor: default;
  transition: background 150ms ease;
}
.ui-table__row:hover {
  background: var(--panel-2);
}
.ui-table__empty {
  text-align: center;
  color: var(--txt-3);
  font-size: 12px;
  padding: 32px 12px;
}
</style>
