<script setup lang="ts">
/* demo：表单页模板示例（演示数据，含前端校验） */
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import FormPageTemplate from '@/views/templates/FormPageTemplate.vue'
import BaseInput from '@/components/ui/BaseInput.vue'

const router = useRouter()

const name = ref('')
const description = ref('')
const threshold = ref('90')
const submitting = ref(false)
const errors = ref<string[]>([])

function validate(): string[] {
  const list: string[] = []
  if (!name.value.trim()) list.push('规则名称必填')
  if (name.value.trim().length > 60) list.push('规则名称不超过 60 字')
  const n = Number(threshold.value)
  if (!threshold.value.trim() || Number.isNaN(n) || n <= 0 || n >= 100) {
    list.push('阈值必须为 0–100 之间的数字')
  }
  return list
}

function submit(): void {
  errors.value = validate()
  if (errors.value.length > 0) return
  submitting.value = true
  // demo：模拟提交成功后返回列表
  setTimeout(() => {
    submitting.value = false
    void router.push('/dev/list')
  }, 600)
}
</script>

<template>
  <FormPageTemplate
    title="新建告警规则（demo）"
    description="演示表单校验与提交流程；提交为前端模拟，不落库。"
    :submitting="submitting"
    :errors="errors"
    submit-text="创建规则"
    @cancel="router.back()"
    @submit="submit"
  >
    <BaseInput v-model="name" label="规则名称" placeholder="例如：数据库连接压力" />
    <BaseInput v-model="description" label="描述" placeholder="选填，说明规则用途" />
    <BaseInput v-model="threshold" label="阈值（%）" placeholder="0–100" />
  </FormPageTemplate>
</template>
