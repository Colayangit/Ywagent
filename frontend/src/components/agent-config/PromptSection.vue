<script setup lang="ts">
import { computed, ref } from 'vue'
import AppIcon from '@/components/icons/AppIcon.vue'
import BaseModal from '@/components/ui/BaseModal.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import { useActionConfirm } from '@/composables/useActionConfirm'

const prompts = defineModel<Record<string, string>>({ required: true })
const ask = useActionConfirm()
const customOnly = ref(false)
const count = computed(() => Object.values(prompts.value).filter(v => v.trim()).length)
const groups = [
  { name: '回答风格', items: [
    { key: 'composeDialog', icon: 'chat', tone: '#5077ec', label: '日常对话', hint: '寒暄和常识问题的语气与详略' },
    { key: 'composeQa', icon: 'layers', tone: '#8462df', label: '知识问答', hint: '如何结合检索结果回答问题' },
    { key: 'composeReport', icon: 'doc', tone: '#009b8d', label: '运维报告', hint: '故障分析报告的结构与措辞' },
  ] },
  { name: '高级行为', items: [
    { key: 'decisionRole', icon: 'topo', tone: '#cc8230', label: '决策角色', hint: '判断用户意图与选择行动的原则' },
    { key: 'continuationRole', icon: 'activity', tone: '#4a82c9', label: '续步判定', hint: '判断证据是否充分、是否继续取证' },
  ] },
]
const expanded = ref('')
const active = computed(() => groups.flatMap(group => group.items).find(item => item.key === expanded.value))
const enlarged = ref(false)
const buffer = ref('')
function update(key: string, value: string) {
  prompts.value = { ...prompts.value, [key]: value }
}
async function reset(key: string, label: string) {
  if (await ask('恢复「' + label + '」的默认提示词？', '将清空这项自定义内容。保存草稿并发布后才会在线上生效。', '恢复默认')) update(key, '')
}
function apply() {
  update(expanded.value, buffer.value)
  enlarged.value = false
}
</script>

<template>
  <div class="prompts">
    <div class="pearl-title"><h2>提示词</h2><button type="button" @click="customOnly=!customOnly; expanded=''">{{ customOnly ? '显示全部' : '仅看自定义 · ' + count }}</button></div>
    <p v-if="customOnly && !count && !expanded" class="intro">暂无自定义提示词</p>
    <p v-else class="intro">留空使用内置提示词。自定义内容随草稿保存，发布后生效。输出格式和工具权限保持不变。</p>
    <section v-for="group in groups" :key="group.name">
      <h4 v-if="!customOnly">{{ group.name }}</h4>
      <article v-for="item in group.items" v-show="!customOnly || prompts[item.key]?.trim() || expanded === item.key" :key="item.key" :class="{ expanded: expanded === item.key }">
        <button type="button" class="summary" :aria-expanded="expanded === item.key"
          @click="expanded = expanded === item.key ? '' : item.key">
          <span class="pearl-glyph" :style="{ '--tone': item.tone }"><AppIcon :name="item.icon" :size="20" /></span>
          <span class="copy">
            <strong>{{ item.label }}</strong>
            <small>{{ expanded === item.key ? item.hint : prompts[item.key]?.trim() || item.hint }}</small>
          </span>
          <span class="badge" :class="{ custom: prompts[item.key]?.trim() }">{{ prompts[item.key]?.trim() ? '自定义' : '内置默认' }}</span>
          <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><path d="m4 6 4 4 4-4" fill="none" stroke="currentColor" stroke-width="1.6"/></svg>
        </button>
        <div v-if="expanded === item.key" class="editor">
          <textarea :value="prompts[item.key] || ''" :aria-label="item.label" rows="7" maxlength="4000"
            placeholder="输入自定义提示词，留空使用内置默认内容"
            @input="update(item.key, ($event.target as HTMLTextAreaElement).value)" />
          <div class="tools">
            <span>{{ prompts[item.key]?.length || 0 }} / 4000</span>
            <button v-if="prompts[item.key]?.trim()" type="button" @click="reset(item.key, item.label)">恢复默认</button>
            <button type="button" @click="buffer = prompts[item.key] || ''; enlarged = true">放大编辑 ↗</button>
          </div>
        </div>
      </article>
    </section>
    <BaseModal v-model:open="enlarged" :title="'编辑提示词 · ' + active?.label" :description="active?.hint" :width="840">
      <textarea v-model="buffer" class="large" maxlength="4000" :aria-label="active?.label" placeholder="留空使用内置默认内容" />
      <template #footer>
        <span style="margin-right:auto">{{ buffer.length }} / 4000</span>
        <BaseButton @click="enlarged = false">取消</BaseButton>
        <BaseButton type="primary" @click="apply">应用到编辑页</BaseButton>
      </template>
    </BaseModal>
  </div>
</template>

<style scoped>
.prompts { min-width: 0; }
.intro, small, .tools { color: var(--aw-muted); font-size: 13px; line-height: 1.6; }
.intro { margin: 0; }
h4 { margin: 18px 0 10px; font-size: 15px; }
article { background: var(--aw-surface); border: 1px solid var(--aw-border-subtle); border-radius: 12px; margin-bottom: 8px; transition: border-color .16s; }
article:hover { border-color: var(--aw-border); }
article.expanded { border-color: var(--aw-focus); }
button { background: transparent; font: inherit; color: inherit; border: none; cursor: pointer; border-radius: 10px; }
.summary, .tools { display: flex; gap: 12px; align-items: center; }
.summary { width: 100%; padding: 14px 18px; text-align: left; }
.copy { flex: 1; min-width: 0; }
small { display: block; margin-top: 4px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.badge { border-radius: 6px; background: var(--aw-input); color: var(--aw-muted); font-size: 12px; padding: 4px 8px; }
.custom { color: var(--aw-focus); background: var(--aw-selected); }
svg { color: var(--aw-muted); }
.expanded .summary > svg { transform: rotate(180deg); }
.editor { padding: 0 18px 14px; }
textarea { display: block; box-sizing: border-box; width: 100%; padding: 14px; resize: vertical; border: 1px solid var(--aw-border, var(--line)); border-radius: 9px; background: var(--aw-input, var(--panel)); color: var(--aw-text, var(--txt)); font: 14px/1.8 var(--font-ui); }
.large { height: 48vh; }
textarea:focus-visible, button:focus-visible { outline: 2px solid var(--aw-focus, var(--acc)); outline-offset: 1px; }
.tools { margin-top: 10px; flex-wrap: wrap; }
.tools span { margin-right: auto; font-variant-numeric: tabular-nums; }
.tools button:last-child { color: var(--aw-focus); }
.tools button:hover { text-decoration: underline; }
</style>
