<script setup lang="ts">
/* demo：详情页模板示例（演示数据） */
import DetailPageTemplate from '@/views/templates/DetailPageTemplate.vue'
import StatusTag from '@/components/ui/StatusTag.vue'
import BaseButton from '@/components/ui/BaseButton.vue'

/* 以下为演示数据（demo） */
const timeline = [
  { time: '22:00:14', text: '触发告警：connection_usage 越限', sub: '峰值 96.4%，阈值 90' },
  { time: '22:01:02', text: '订单服务超时上升', sub: '归并至本事件 · 下游观测' },
  { time: '22:03:10', text: '命中规则 DB_CONNECTION_PRESSURE v2', sub: '判定 suspected · analysis_run v3' },
  { time: '22:07:03', text: '指标回落 · 恢复确认中', sub: '确认计时 2m41s' },
]

const evidence = [
  { state: 'SUPPORT', name: 'connection_usage 峰值 96.4%（阈值 90）', meta: '覆盖 0.94' },
  { state: 'SUPPORT', name: '超阈持续 5m42s，时序与告警吻合', meta: 'v2' },
  { state: 'MISSING', name: 'pool_wait_time（连接池等待时间）', meta: 'UNKNOWN' },
]
</script>

<template>
  <DetailPageTemplate
    title="订单数据库连接压力（demo）"
    meta="INC-20261130-000143 · 触发 2026-11-30 22:00:14 · order-db-01 金仓主库"
  >
    <template #tags>
      <StatusTag tone="critical" text="HIGH" />
      <StatusTag tone="warning" text="RECOVERING · 确认窗 2m41s" />
    </template>
    <template #actions>
      <BaseButton>创建工单</BaseButton>
      <BaseButton type="primary">重新分析</BaseButton>
    </template>

    <template #left>
      <section class="block">
        <h2 class="block__title">时间线</h2>
        <ol class="timeline">
          <li v-for="item in timeline" :key="item.time" class="timeline__item">
            <span class="timeline__time mono">{{ item.time }}</span>
            <div>
              <div class="timeline__text">{{ item.text }}</div>
              <div class="timeline__sub">{{ item.sub }}</div>
            </div>
          </li>
        </ol>
      </section>
    </template>

    <template #right>
      <section class="block">
        <h2 class="block__title">根因结论</h2>
        <p class="rca">
          suspected（疑似）：数据库连接压力传导至订单与支付链路。证据等级 medium，因
          pool_wait_time 缺失（UNKNOWN），关闭前需人工复核。
        </p>
        <ul class="evidence">
          <li v-for="item in evidence" :key="item.name" class="evidence__item">
            <StatusTag
              :tone="item.state === 'SUPPORT' ? 'ok' : 'neutral'"
              :text="item.state === 'SUPPORT' ? '支持' : '缺失'"
            />
            <span class="evidence__name">{{ item.name }}</span>
            <span class="evidence__meta mono">{{ item.meta }}</span>
          </li>
        </ul>
      </section>
    </template>
  </DetailPageTemplate>
</template>

<style scoped>
.block {
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 8px;
  padding: 14px 16px;
}
.block__title {
  font-size: 14px;
  font-weight: 600;
  color: var(--txt);
  margin-bottom: 10px;
}
.timeline {
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.timeline__item {
  display: flex;
  gap: 12px;
}
.timeline__time {
  flex: none;
  width: 64px;
  font-size: 12px;
  color: var(--txt-3);
}
.timeline__text {
  font-size: 12.5px;
  color: var(--txt);
}
.timeline__sub {
  font-size: 12px;
  color: var(--txt-2);
}
.rca {
  font-size: 12.5px;
  color: var(--txt-strong);
  line-height: 1.65;
  margin-bottom: 10px;
}
.evidence {
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.evidence__item {
  display: flex;
  align-items: center;
  gap: 8px;
}
.evidence__name {
  font-size: 12.5px;
  color: var(--txt);
}
.evidence__meta {
  margin-left: auto;
  font-size: 12px;
  color: var(--txt-3);
}
</style>
