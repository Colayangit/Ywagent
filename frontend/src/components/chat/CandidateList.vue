<script setup lang="ts">
/* 行式候选列表：radio + 序号 + 倒计时 */
import { computed, onMounted, onUnmounted, ref } from 'vue'
import type { CandidateSet } from '@/api/types'

const props = defineProps<{ set: CandidateSet; chosenIndex: number | null; remainMs: number }>()
const emit = defineEmits<{ select: [setId: string, index: number] }>()
const remain = ref(props.remainMs)
let timer: number | undefined

onMounted(() => {
  timer = window.setInterval(() => {
    remain.value = Math.max(0, remain.value - 1000)
  }, 1000)
})
onUnmounted(() => window.clearInterval(timer))

const remainText = computed(() => {
  const s = Math.floor(remain.value / 1000)
  return `${Math.floor(s / 60)}m${String(s % 60).padStart(2, '0')}s`
})
function pick(index: number) {
  emit('select', props.set.candidate_set_id, index)
}
</script>

<template>
  <div class="cand fade-in">
    <h3>候选事件（请确认归属）</h3>
    <button
      v-for="opt in props.set.options"
      :key="opt.index"
      class="row focusable"
      :class="{ pick: props.chosenIndex === opt.index }"
      :disabled="remain === 0 || props.chosenIndex !== null"
      @click="pick(opt.index)"
    >
      <span class="radio" />
      <span class="idx">{{ opt.index }}</span>
      <span class="body-cell">
        <span class="t">{{ opt.label }}</span>
        <span class="sub"> · {{ opt.summary }}</span>
      </span>
      <span class="time">{{ props.set.expires_at.slice(11, 19) }}</span>
    </button>
    <div class="cd" :class="{ expired: remain === 0 }">
      <template v-if="remain > 0">选择倒计时 <b>{{ remainText }}</b>，超时后按默认归并策略并入事件 1</template>
      <template v-else>已超时，系统将按默认归并策略处理</template>
    </div>
  </div>
</template>

<style scoped>
.cand {
  max-width: 78%;
}
h3 {
  font-size: 14px;
  font-weight: 600;
  margin-bottom: 8px;
}
.row {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 8px 12px;
  border: 1px solid var(--line);
  border-radius: 8px;
  margin-bottom: 6px;
  cursor: pointer;
  background: transparent;
  text-align: left;
  font-size: 13px;
}
.row:hover {
  background: var(--panel-2);
  border-color: var(--line-hi);
}
.row.pick {
  border-color: var(--acc);
  background: var(--acc-12);
}
.radio {
  width: 14px;
  height: 14px;
  border-radius: 50%;
  border: 1.5px solid var(--line-hi);
  display: grid;
  place-items: center;
  flex: none;
}
.row.pick .radio {
  border-color: var(--acc);
}
.row.pick .radio::after {
  content: '';
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--acc);
}
.idx {
  font-family: var(--font-mono);
  font-size: 12px;
  color: var(--txt-3);
}
.t {
  color: var(--txt);
}
.sub {
  font-size: 12px;
  color: var(--txt-2);
}
.time {
  margin-left: auto;
  font-family: var(--font-mono);
  font-size: 12px;
  color: var(--txt-2);
  white-space: nowrap;
}
.cd {
  font-size: 12px;
  color: var(--txt-3);
  margin-top: 4px;
}
.cd b {
  color: var(--warn);
  font-family: var(--font-mono);
  font-weight: 400;
}
.cd.expired {
  color: var(--warn);
}
</style>
