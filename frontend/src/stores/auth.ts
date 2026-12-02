/* 会话状态：token 存 localStorage，login/logout/fetchMe
 * 接口：07-接口契约 §2.0 identity（POST /auth/login、POST /auth/logout、GET /auth/me） */
import { ref } from 'vue'
import { defineStore } from 'pinia'
import { getToken, request, setToken } from '@/api/client'

const USE_MOCK = (import.meta.env.VITE_USE_MOCK ?? 'true').toLowerCase() !== 'false'

export interface Me {
  id: string
  username: string
  displayName: string
  roles: string[]
}

export const useAuthStore = defineStore('auth', () => {
  const token = ref<string | null>(getToken())
  const me = ref<Me | null>(null)
  const loading = ref(false)

  function isLoggedIn(): boolean {
    return !!token.value
  }

  async function login(username: string, password: string): Promise<void> {
    loading.value = true
    try {
      if (USE_MOCK) {
        // 纯前端演示：任何非空账号均可登录
        if (!username || !password) {
          throw Object.assign(new Error('请输入账号与密码'), { name: 'MockAuthError' })
        }
        token.value = `mock-token-${Date.now().toString(36)}`
      } else {
        const data = await request<{ token: string; user: Me }>('/api/v1/auth/login', {
          method: 'POST',
          body: { username, password },
        })
        token.value = data.token
        me.value = data.user
      }
      setToken(token.value)
      if (!me.value) await fetchMe()
    } finally {
      loading.value = false
    }
  }

  async function fetchMe(): Promise<Me | null> {
    if (!token.value) return null
    if (USE_MOCK) {
      me.value = {
        id: '01JE8Q7XUSERDEMO0001',
        username: 'demo',
        displayName: '演示值班工程师',
        roles: ['ops_oncall'],
      }
      return me.value
    }
    me.value = await request<Me>('/api/v1/auth/me')
    return me.value
  }

  async function logout(): Promise<void> {
    try {
      if (!USE_MOCK) await request<void>('/api/v1/auth/logout', { method: 'POST' })
    } catch {
      /* 后端登出失败也继续本地清理 */
    }
    token.value = null
    me.value = null
    setToken(null)
  }

  /** client.ts 401 清 token 后同步内存态 */
  function clearLocal(): void {
    token.value = null
    me.value = null
  }

  return { token, me, loading, isLoggedIn, login, logout, fetchMe, clearLocal }
})
