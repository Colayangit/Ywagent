<script setup lang="ts">
/* 表单页模板：标题 + 表单插槽 + 校验错误汇总 + 提交/取消 */
import BaseButton from '@/components/ui/BaseButton.vue'

withDefaults(
  defineProps<{
    title: string
    description?: string
    submitting?: boolean
    errors?: string[]
    submitText?: string
  }>(),
  { description: '', submitting: false, errors: () => [], submitText: '提交' },
)

const emit = defineEmits<{ submit: []; cancel: [] }>()
</script>

<template>
  <div class="form-page">
    <h1 class="form-page__title">{{ title }}</h1>
    <p v-if="description" class="form-page__desc">{{ description }}</p>
    <form class="form-page__card fade-in" @submit.prevent="emit('submit')">
      <div class="form-page__fields">
        <slot />
      </div>
      <ul v-if="errors.length > 0" class="form-page__errors">
        <li v-for="msg in errors" :key="msg">{{ msg }}</li>
      </ul>
      <div class="form-page__actions">
        <BaseButton type="ghost" :disabled="submitting" @click="emit('cancel')">取消</BaseButton>
        <BaseButton type="primary" native-type="submit" :loading="submitting">
          {{ submitText }}
        </BaseButton>
      </div>
    </form>
  </div>
</template>

<style scoped>
.form-page {
  max-width: 640px;
  margin: 0 auto;
  padding: 24px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.form-page__title {
  font-size: 20px;
  font-weight: 700;
  color: var(--txt);
}
.form-page__desc {
  font-size: 12.5px;
  color: var(--txt-2);
}
.form-page__card {
  margin-top: 8px;
  padding: 20px;
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 8px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.form-page__fields {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.form-page__errors {
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 12px;
  color: var(--sev);
}
.form-page__errors li::before {
  content: '· ';
}
.form-page__actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>
