<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import AppIcon from '@/components/icons/AppIcon.vue'

const route = useRoute()
const title = computed(() => String(route.meta.title ?? '配置能力'))
const group = computed(() => String(route.meta.group ?? '配置中心'))
const capability = computed(() => String(route.meta.capability ?? ''))
const backend = computed(() => String(route.meta.backend ?? '后端接口待补充'))
</script>

<template>
  <div class="boundary-page">
    <header>
      <p class="kicker">{{ group }}</p>
      <h1>{{ title }}</h1>
      <p>{{ capability }}</p>
    </header>
    <section class="status-panel">
      <div class="status-icon"><AppIcon name="node" :size="20" /></div>
      <div>
        <span class="status-label"><span class="dot" />接口待开发</span>
        <h2>前端入口已登记，暂不提供伪操作</h2>
        <p>{{ backend }}</p>
      </div>
    </section>
    <section class="contract-panel">
      <h2>接入约定</h2>
      <ul>
        <li>后端接口完成后沿用统一 Bearer 鉴权、错误信封和审计规范</li>
        <li>列表接口使用统一分页信封，状态修改使用 expected_revision 乐观锁</li>
        <li>未完成前不返回模拟成功结果，也不会写入本地假数据</li>
      </ul>
    </section>
  </div>
</template>

<style scoped>
.boundary-page{width:100%;max-width:1100px;padding:40px 32px}.kicker{margin-bottom:8px;color:var(--acc);font:12px/1 var(--font-mono)}h1{font-size:32px;line-height:1.15;font-weight:500}header>p:last-child{max-width:720px;margin-top:12px;color:var(--txt-2);font-size:14px}.status-panel{display:grid;grid-template-columns:48px 1fr;gap:16px;margin-top:32px;padding:24px;border:1px solid var(--line);border-radius:14px;background:var(--panel)}.status-icon{width:48px;height:48px;display:grid;place-items:center;border-radius:12px;background:var(--warn-bg);color:var(--warn)}.status-label{display:flex;align-items:center;gap:8px;color:var(--warn);font-size:12px}.dot{width:8px;height:8px;border-radius:50%;background:var(--warn)}h2{margin-top:8px;font-size:17px;font-weight:500}.status-panel p{margin-top:8px;color:var(--txt-2);font-size:13px}.contract-panel{margin-top:16px;padding:24px;border:1px solid var(--line);border-radius:14px;background:var(--panel)}.contract-panel h2{margin:0}.contract-panel ul{display:grid;gap:10px;margin:16px 0 0 18px;color:var(--txt-2);font-size:13px}
</style>
