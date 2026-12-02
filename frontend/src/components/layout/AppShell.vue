<script setup lang="ts">
/* 48px 顶栏 + 56px 图标栏 + 200px 二级导航 + 主区 + 380px 可折叠工作区 */
import { computed, ref } from 'vue'
import { useRoute } from 'vue-router'
import AppIcon from '@/components/icons/AppIcon.vue'
import { useSessionStore } from '@/stores/session'

const route = useRoute()
const session = useSessionStore()
const panelCollapsed = ref(false)
const active = computed(() => {
  if (route.name === 'incident-detail' || route.name === 'incident-list') return 'incident'
  if (route.name === 'tickets') return 'tickets'
  if (route.name === 'jobs') return 'jobs'
  return 'chat'
})
</script>

<template>
  <div class="screen">
    <!-- 顶栏 48px -->
    <header class="topbar">
      <div class="tb-logo">
        <span class="mark"><AppIcon name="star" :size="12" /></span>智能运维助手
      </div>
      <div class="tb-search focusable" tabindex="0">
        <AppIcon name="search" :size="13" />搜索事件、资产、工单…
        <kbd>Ctrl K</kbd>
      </div>
      <div class="tb-right">
        <button class="chip"><AppIcon name="env" :size="12" />生产环境 · PROD</button>
        <button class="chip"><AppIcon name="clock" :size="12" /><span class="mono">近 24 小时</span></button>
        <div class="tb-drawer">
          <span v-if="session.runStatus === 'running'" class="spin" />
          <AppIcon v-else name="check" :size="13" class="done-ico" />
          <span class="mono">
            analysis_run v3 · {{ { idle: '空闲', running: '运行中', completed: '已完成', failed: '失败', canceled: '已取消' }[session.runStatus] }}
          </span>
          <AppIcon name="chevronRight" :size="12" />
        </div>
      </div>
    </header>

    <div class="body">
      <!-- 56px 图标栏 -->
      <nav class="rail">
        <router-link class="ico focusable" :class="{ on: active === 'chat' }" to="/" title="对话">
          <AppIcon name="chat" />
        </router-link>
        <router-link class="ico focusable" :class="{ on: active === 'incident' }" to="/incidents" title="事件">
          <AppIcon name="alert" />
        </router-link>
        <span class="ico focusable" tabindex="0" title="资产"><AppIcon name="server" /></span>
        <router-link class="ico focusable" :class="{ on: active === 'tickets' }" to="/tickets" title="工单">
          <AppIcon name="doc" />
        </router-link>
        <router-link class="ico focusable" :class="{ on: active === 'jobs' }" to="/jobs" title="任务">
          <AppIcon name="node" />
        </router-link>
        <span class="gap" />
        <span class="ico focusable" tabindex="0" title="设置"><AppIcon name="gear" /></span>
      </nav>

      <!-- 200px 二级导航 -->
      <nav class="nav">
        <h6>运维工作台</h6>
        <router-link class="focusable" :class="{ on: active === 'chat' }" to="/">
          <AppIcon name="chat" :size="14" />智能对话
        </router-link>
        <router-link class="focusable" :class="{ on: active === 'incident' }" to="/incidents">
          <AppIcon name="alert" :size="14" />进行中事件<span class="cnt">1</span>
        </router-link>
        <router-link class="focusable" :class="{ on: active === 'tickets' }" to="/tickets">
          <AppIcon name="doc" :size="14" />工单列表
        </router-link>
        <router-link class="focusable" :class="{ on: active === 'jobs' }" to="/jobs">
          <AppIcon name="node" :size="14" />任务列表
        </router-link>
        <a class="focusable" tabindex="0"><AppIcon name="history" :size="14" />历史事件</a>
        <div class="hr" />
        <h6>本次会话</h6>
        <a class="focusable" tabindex="0"><span class="mono nav-inc">INC-20261130-000143</span></a>
        <a class="focusable" tabindex="0"><AppIcon name="refresh" :size="14" />新会话</a>
      </nav>

      <!-- 主区 -->
      <main class="main"><slot /></main>

      <!-- 380px 工作区：详情页不渲染，由视图控制 -->
      <slot name="workspace" />
    </div>
  </div>
</template>

<style scoped>
.screen {
  height: 100vh;
  display: flex;
  flex-direction: column;
}
.topbar {
  height: 48px;
  flex: none;
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 0 16px;
  background: var(--panel);
  border-bottom: 1px solid var(--line);
}
.tb-logo {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 600;
  font-size: 13px;
}
.tb-logo .mark {
  width: 22px;
  height: 22px;
  border-radius: 6px;
  background: var(--acc-12);
  border: 1px solid rgba(108, 140, 255, 0.35);
  display: grid;
  place-items: center;
  color: var(--acc);
}
.tb-search {
  flex: 1;
  max-width: 520px;
  margin: 0 auto;
  height: 30px;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 10px;
  background: var(--panel-2);
  border: 1px solid var(--line);
  border-radius: 8px;
  color: var(--txt-3);
  font-size: 12px;
  cursor: text;
}
.tb-search:hover {
  border-color: var(--line-hi);
}
.tb-search kbd {
  margin-left: auto;
  font: 11px var(--font-mono);
  color: var(--txt-3);
  border: 1px solid var(--line);
  border-radius: 4px;
  padding: 1px 5px;
  background: var(--bg);
}
.tb-right {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-left: auto;
}
.tb-drawer {
  display: flex;
  align-items: center;
  gap: 6px;
  color: var(--txt-2);
  cursor: pointer;
}
.done-ico {
  color: var(--ok);
}
.spin {
  width: 12px;
  height: 12px;
  border-radius: 50%;
  border: 1.5px solid var(--line-hi);
  border-top-color: var(--acc);
  animation: sp 1.2s linear infinite;
}
@keyframes sp {
  to {
    transform: rotate(360deg);
  }
}
.body {
  flex: 1;
  display: flex;
  min-height: 0;
}
.rail {
  width: 56px;
  flex: none;
  background: var(--panel);
  border-right: 1px solid var(--line);
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 10px 0;
  gap: 4px;
}
.rail .ico {
  width: 36px;
  height: 36px;
  border-radius: 8px;
  display: grid;
  place-items: center;
  color: var(--txt-3);
  cursor: pointer;
  position: relative;
}
.rail .ico:hover {
  background: var(--panel-2);
  color: var(--txt-2);
}
.rail .ico.on {
  background: var(--acc-12);
  color: var(--acc);
}
.rail .ico.on::before {
  content: '';
  position: absolute;
  left: -10px;
  top: 9px;
  width: 2px;
  height: 18px;
  background: var(--acc);
  border-radius: 2px;
}
.rail .gap {
  flex: 1;
}
.nav {
  width: 200px;
  flex: none;
  background: var(--panel);
  border-right: 1px solid var(--line);
  padding: 14px 8px;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.nav h6 {
  font-size: 12px;
  font-weight: 400;
  color: var(--txt-3);
  padding: 6px 10px 4px;
  letter-spacing: 0.02em;
}
.nav a {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 10px;
  border-radius: 6px;
  color: var(--txt-2);
  text-decoration: none;
  font-size: 13px;
  cursor: pointer;
}
.nav a:hover {
  background: var(--panel-2);
  color: var(--txt);
}
.nav a.on {
  background: var(--acc-12);
  color: var(--txt);
}
.nav a .cnt {
  margin-left: auto;
  font: 11px var(--font-mono);
  color: var(--txt-3);
}
.nav .nav-inc {
  color: var(--txt-2);
}
.nav .hr {
  height: 1px;
  background: var(--line);
  margin: 8px 6px;
}
.main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
}
</style>
