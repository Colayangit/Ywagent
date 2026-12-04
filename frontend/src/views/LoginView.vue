<script setup lang="ts">
/* 登录页：VITE_USE_MOCK=true 时本地直接签发假 token，纯前端可演示 */
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseInput from '@/components/ui/BaseInput.vue'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()

const username = ref('admin')
const password = ref('CHANGE_ME_ADMIN_PASSWORD')
const error = ref('')
const useMock = (import.meta.env.VITE_USE_MOCK ?? 'false').toLowerCase() === 'true'

async function submit(): Promise<void> {
  error.value = ''
  try {
    await auth.login(username.value.trim(), password.value)
    const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : '/'
    void router.push(redirect)
  } catch (e) {
    error.value = e instanceof Error ? e.message : '登录失败，请稍后重试'
  }
}
</script>

<template>
  <div class="login-wrap">
    <form class="login-card fade-in" @submit.prevent="submit">
      <div class="brand">
        <span class="mark">
          <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5">
            <rect x="2.5" y="2.5" width="11" height="11" rx="2.5" />
            <path d="M5.5 8h5M8 5.5v5" />
          </svg>
        </span>
        <span class="name">智能运维助手</span>
      </div>
      <div class="title">登录管理端</div>
      <BaseInput v-model="username" label="账号" placeholder="请输入账号" autocomplete="username" />
      <BaseInput
        v-model="password"
        label="密码"
        type="password"
        placeholder="请输入密码"
        autocomplete="current-password"
      />
      <div v-if="error" class="error" role="alert">{{ error }}</div>
      <BaseButton type="primary" block :loading="auth.loading" native-type="submit">
        登录
      </BaseButton>
      <p class="hint">{{ useMock ? '当前为前端演示模式，账号密码任意非空即可进入' : '使用平台账号登录，权限由后端实时校验' }}</p>
    </form>
  </div>
</template>

<style scoped>
.login-wrap {
  min-height: 100vh;
  display: grid;
  place-items: center;
  background: var(--bg);
}
.login-card {
  width: 320px;
  padding: 24px;
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 8px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.brand {
  display: flex;
  align-items: center;
  gap: 8px;
}
.mark {
  width: 22px;
  height: 22px;
  border-radius: 6px;
  background: var(--acc-12);
  border: 1px solid rgba(108, 140, 255, 0.35);
  display: grid;
  place-items: center;
  color: var(--acc);
}
.name {
  font-size: 13px;
  font-weight: 600;
}
.title {
  font-size: 20px;
  font-weight: 700;
  color: var(--txt);
}
.error {
  font-size: 12px;
  color: var(--sev);
  background: var(--sev-bg);
  border-radius: 4px;
  padding: 6px 10px;
}
.hint {
  font-size: 12px;
  color: var(--txt-3);
  line-height: 1.6;
}
</style>
