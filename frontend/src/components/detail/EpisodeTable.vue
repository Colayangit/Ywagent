<script setup lang="ts">
/* 发作（episode）表 */
import type { EpisodeRow } from '@/api/types'

const props = defineProps<{ rows: EpisodeRow[] }>()
</script>

<template>
  <table>
    <thead>
      <tr><th>发作</th><th>开始</th><th>结束</th><th>持续</th><th>状态</th><th>说明</th></tr>
    </thead>
    <tbody>
      <tr v-for="r in props.rows" :key="r.episodeNo">
        <td class="mono">{{ r.episodeNo }}</td>
        <td class="mono">{{ r.start }}</td>
        <td class="mono">{{ r.end }}</td>
        <td>{{ r.duration }}</td>
        <td><span class="pill" :class="r.state.tone"><span class="dot" :class="r.state.tone" />{{ r.state.text }}</span></td>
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
