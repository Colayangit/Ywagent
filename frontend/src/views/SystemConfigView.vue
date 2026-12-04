<script setup lang="ts">
import AppIcon from '@/components/icons/AppIcon.vue'

const groups = [
  {
    title: '系统配置',
    desc: '平台身份、权限与治理',
    items: [
      { title: '用户管理', desc: '账号、状态与组织归属', to: '/system-admin/users', icon: 'users', ready: true },
      { title: '组织管理', desc: '组织树与数据范围', to: '/system-admin/organizations', icon: 'node', ready: true },
      { title: '角色与权限', desc: '角色、权限码和授权关系', to: '/system-admin/roles', icon: 'key', ready: true },
      { title: '操作日志', desc: '变更与外部写操作审计', to: '/system-admin/audit-logs', icon: 'history', ready: true },
      { title: '菜单管理', desc: '菜单树和角色可见范围', to: '/system-admin/menus', icon: 'table', ready: true },
    ],
  },
  {
    title: '通用配置',
    desc: '智能体运行依赖与平台资源',
    items: [
      { title: '数据库管理', desc: 'TABLE、HTTP 与增量同步', to: '/datasources', icon: 'server', ready: true },
      { title: '探针管理', desc: '服务器登记、下发与升级', to: '/probes', icon: 'probe', ready: true },
      { title: '图谱管理', desc: 'Neo4j 连接、试连与运行期切换', to: '/graph-config', icon: 'topo', ready: true },
      { title: '容器管理', desc: '镜像、环境、部署与回滚', to: '/containers', icon: 'box', ready: true },
      { title: '知识库配置', desc: 'RAG 文档、Wiki 与知识集', to: '/knowledge', icon: 'doc', ready: true },
      { title: '模型配置', desc: '能力路由、回退链与配额', to: '/models', icon: 'brain', ready: true },
      { title: '对话管理', desc: '会话、消息与运行上下文', to: '/conversation-config', icon: 'chat', ready: true },
      { title: '接口管理', desc: 'API Key 与内嵌令牌', to: '/interfaces', icon: 'key', ready: true },
    ],
  },
  {
    title: '业务配置',
    desc: '从规则、知识到智能体发布',
    items: [
      { title: '规则构建', desc: '绑定数据源和接口形成规则', to: '/rules', icon: 'git', ready: true },
      { title: '图谱构建', desc: '按规则构建并发布图谱', to: '/topology', icon: 'topo', ready: true },
      { title: '知识集构建', desc: '组织知识库和图谱关系', to: '/knowledge-sets', icon: 'doc', ready: true },
      { title: '服务授权', desc: '用户/角色 × 知识集、资产范围、工具集与智能体', to: '/service-authorization', icon: 'key', ready: true },
      { title: '智能体发布', desc: '配置快照、API、内嵌与回滚', to: '/assistant-config', icon: 'send', ready: true },
    ],
  },
]
</script>

<template>
  <div class="config-page">
    <header class="hero">
      <div>
        <p class="kicker">配置中心</p>
        <h1>组织智能体的运行能力</h1>
        <p>系统配置负责治理，通用配置维护资源，业务配置将规则、图谱和知识发布为可用智能体。</p>
      </div>
      <div class="summary"><span class="live-dot" /><div><strong>18 项配置</strong><span>已实现能力直接连接后端</span></div></div>
    </header>

    <div class="group-grid">
      <section v-for="group in groups" :key="group.title" class="config-group">
        <header><div><h2>{{ group.title }}</h2><p>{{ group.desc }}</p></div><span class="mono">{{ group.items.length }}</span></header>
        <div class="config-list">
          <router-link v-for="item in group.items" :key="item.to" :to="item.to" class="config-row">
            <span class="item-icon"><AppIcon :name="item.icon" :size="17" /></span>
            <span class="item-copy"><strong>{{ item.title }}</strong><small>{{ item.desc }}</small></span>
            <span v-if="!item.ready" class="pending">待接入</span>
            <AppIcon name="chevronRight" :size="15" />
          </router-link>
        </div>
      </section>
    </div>

    <section class="boundary"><span class="dot" /><strong>能力边界</strong><p>MinIO 与 Neo4j 连接仍由部署环境变量管理（连接 CRUD 尚未开放）；工具集/智能体的服务授权当前为登记态，运行期仍按权限码与发布指针控制。其余系统配置已全部接入真实接口。</p></section>
  </div>
</template>

<style scoped>
.config-page{width:100%;max-width:1560px;margin:0 auto;padding:32px}.hero{display:flex;align-items:flex-end;justify-content:space-between;gap:32px;padding:24px 0 32px;border-bottom:1px solid var(--line)}.kicker{margin-bottom:8px;color:var(--acc);font:12px/1 var(--font-mono)}h1{font-size:34px;line-height:1.1;font-weight:500}.hero>div>p:last-child{max-width:720px;margin-top:12px;color:var(--txt-2);font-size:14px}.summary{display:flex;align-items:center;gap:12px;padding:14px 16px;border:1px solid var(--line);border-radius:12px;background:var(--panel)}.live-dot{width:9px;height:9px;border-radius:50%;background:var(--ok);box-shadow:0 0 0 4px var(--ok-bg)}.summary div{display:flex;flex-direction:column}.summary strong{font-size:13px;font-weight:500}.summary span:last-child{margin-top:2px;color:var(--txt-3);font-size:12px}.group-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px;margin-top:24px}.config-group{align-self:start;border:1px solid var(--line);border-radius:14px;background:var(--panel);overflow:hidden}.config-group>header{display:flex;align-items:flex-start;justify-content:space-between;padding:20px;border-bottom:1px solid var(--line)}h2{font-size:17px;font-weight:500}.config-group header p{margin-top:4px;color:var(--txt-3);font-size:12px}.config-group header>.mono{color:var(--txt-3)}.config-list{padding:8px}.config-row{min-height:56px;display:flex;align-items:center;gap:12px;padding:8px 10px;border-radius:9px;color:inherit;text-decoration:none;transition:background-color 120ms var(--ease)}.config-row:hover{background:var(--raised)}.item-icon{width:32px;height:32px;display:grid;place-items:center;flex:none;border-radius:8px;background:var(--acc-12);color:var(--acc)}.item-copy{min-width:0;display:flex;flex:1;flex-direction:column}.item-copy strong{font-size:13px;font-weight:500}.item-copy small{margin-top:2px;color:var(--txt-3);font-size:11px}.pending{padding:2px 6px;border-radius:5px;background:var(--warn-bg);color:var(--warn);font-size:10px;white-space:nowrap}.config-row>svg{color:var(--txt-3)}.boundary{display:flex;align-items:center;gap:10px;margin-top:16px;padding:14px 18px;border:1px solid var(--line);border-radius:12px;background:var(--panel);font-size:12px}.boundary .dot{width:8px;height:8px;border-radius:50%;background:var(--warn)}.boundary strong{font-weight:500}.boundary p{color:var(--txt-2)}@media(max-width:1280px){.group-grid{grid-template-columns:1fr 1fr}.config-group:last-child{grid-column:1/-1}}@media(max-width:760px){.config-page{padding:20px}.hero{align-items:flex-start;flex-direction:column}.group-grid{grid-template-columns:1fr}.config-group:last-child{grid-column:auto}.boundary{align-items:flex-start;flex-wrap:wrap}}
</style>
