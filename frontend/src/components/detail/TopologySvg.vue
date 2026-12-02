<script setup lang="ts">
/* 依赖拓扑：内联 SVG 节点连线 + 语义状态点 */
import { computed } from 'vue'
import type { TopologyEdge, TopologyNode } from '@/api/types'

const props = defineProps<{ topo: { nodes: TopologyNode[]; edges: TopologyEdge[] }; compact?: boolean }>()

const TONE_COLOR: Record<string, string> = {
  sev: '#F2777A',
  warn: '#E2A336',
  ok: '#4CC38A',
  na: '#8B93A5',
}
const NW = 150
const NH = 44

const nodeById = computed(() => Object.fromEntries(props.topo.nodes.map((n) => [n.id, n])))

const edges = computed(() =>
  props.topo.edges.map((e) => {
    const a = nodeById.value[e.from]
    const b = nodeById.value[e.to]
    if (!a || !b) return null
    const x1 = a.x + NW
    const y1 = a.y + NH / 2
    const x2 = b.x
    const y2 = b.y + NH / 2
    const mx = (x1 + x2) / 2
    return {
      d: `M${x1} ${y1} C ${mx} ${y1}, ${mx} ${y2}, ${x2} ${y2}`,
      hot: e.hot,
    }
  }).filter((x): x is { d: string; hot: boolean } => x !== null),
)

const width = computed(() =>
  Math.max(...props.topo.nodes.map((n) => n.x + NW), 0) + 20,
)
const height = computed(() =>
  Math.max(...props.topo.nodes.map((n) => n.y + NH), 0) + 20,
)
</script>

<template>
  <div class="topo-wrap">
    <svg :width="width" :height="height" :viewBox="`0 0 ${width} ${height}`">
      <g v-for="(e, i) in edges" :key="i">
        <path class="tedge" :class="{ hot: e.hot }" :d="e.d" />
        <circle :cx="0" cy="0" r="0" />
      </g>
      <g v-for="n in topo.nodes" :key="n.id" class="tnode">
        <rect :x="n.x" :y="n.y" :width="NW" :height="NH" rx="6" />
        <circle :cx="n.x + 16" :cy="n.y + NH / 2" r="4" :fill="TONE_COLOR[n.tone]" />
        <text :x="n.x + 32" :y="n.y + 19">{{ n.name }}</text>
        <text class="mono" :x="n.x + 32" :y="n.y + 35">{{ n.sub }}</text>
      </g>
    </svg>
  </div>
</template>

<style scoped>
.topo-wrap {
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 8px;
  padding: 16px;
  display: flex;
  align-items: center;
  justify-content: center;
}
.tnode rect {
  fill: var(--panel-2);
  stroke: var(--line-hi);
}
.tnode text {
  fill: var(--txt);
  font-size: 12px;
  font-family: var(--font-ui);
}
.tnode text.mono {
  fill: var(--txt-3);
  font-size: 11px;
  font-family: var(--font-mono);
}
.tedge {
  stroke: var(--line-hi);
  stroke-width: 1.5;
  fill: none;
}
.tedge.hot {
  stroke: var(--sev);
  stroke-dasharray: 4 3;
}
</style>
