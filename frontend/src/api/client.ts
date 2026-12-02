/* 与 07-接口契约 §1.3 错误信封对齐 */

export interface ApiError {
  code: string
  message: string
  details?: Record<string, unknown>
  request_id?: string
}

export class ApiClientError extends Error {
  readonly code: string
  readonly details?: Record<string, unknown>
  readonly requestId?: string
  readonly status: number

  constructor(status: number, envelope: ApiError) {
    super(envelope.message)
    this.name = 'ApiClientError'
    this.status = status
    this.code = envelope.code
    this.details = envelope.details
    this.requestId = envelope.request_id
  }
}

/** 生成/透传 X-Request-ID */
export function makeRequestId(): string {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) {
    return crypto.randomUUID()
  }
  return `req-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`
}

/* ---------- snake_case ↔ camelCase 边界映射 ----------
 * 后端契约统一 snake_case，前端组件层统一 camelCase。
 * serialize：请求体 camel → snake；deserialize：响应体 snake → camel。
 */
const SNAKE_RE = /_[a-z0-9]/g

export function snakeToCamel(key: string): string {
  return key.replace(SNAKE_RE, (m) => m[1].toUpperCase())
}

export function camelToSnake(key: string): string {
  return key.replace(/[A-Z0-9]/g, (m) => `_${m.toLowerCase()}`)
}

function mapKeysDeep(value: unknown, mapKey: (k: string) => string): unknown {
  if (Array.isArray(value)) return value.map((v) => mapKeysDeep(v, mapKey))
  if (value && typeof value === 'object' && !(value instanceof Date)) {
    const out: Record<string, unknown> = {}
    for (const [k, v] of Object.entries(value as Record<string, unknown>)) {
      out[mapKey(k)] = mapKeysDeep(v, mapKey)
    }
    return out
  }
  return value
}

/** 请求体 camelCase → snake_case */
export function serialize<T>(body: T): unknown {
  return mapKeysDeep(body, camelToSnake)
}

/** 响应体 snake_case → camelCase */
export function deserialize<T>(data: unknown): T {
  return mapKeysDeep(data, snakeToCamel) as T
}

/* ---------- token 存取（auth store 与 SSE 复用） ---------- */
export const TOKEN_KEY = 'ops_token'

export function getToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY)
  } catch {
    return null
  }
}

export function setToken(token: string | null): void {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token)
    else localStorage.removeItem(TOKEN_KEY)
  } catch {
    /* localStorage 不可用时仅内存态 */
  }
}

/** 会话失效码：401 或 AUTH-1002（令牌无效）/ AUTH-1003（会话已撤销） */
const SESSION_EXPIRED_CODES = new Set(['AUTH-1002', 'AUTH-1003'])

function handleSessionExpired(): void {
  setToken(null)
  // 动态引入避免循环依赖；当前已在登录页则不重复跳转
  void import('@/router').then(({ router }) => {
    if (router.currentRoute.value.path !== '/login') {
      void router.push('/login')
    }
  })
}

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'DELETE'
  body?: unknown
  headers?: Record<string, string>
  signal?: AbortSignal
  /** 关闭响应体 camelCase 转换（按原始 snake_case 契约类型消费时使用） */
  raw?: boolean
}

/** fetch 封装：JSON 编解码 + 错误信封解析 + X-Request-ID + Bearer token + 边界映射 */
export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const requestId = makeRequestId()
  const token = getToken()
  const res = await fetch(path, {
    method: options.method ?? 'GET',
    headers: {
      'Content-Type': 'application/json; charset=utf-8',
      'X-Request-ID': requestId,
      Accept: 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(options.headers ?? {}),
    },
    body: options.body !== undefined ? JSON.stringify(serialize(options.body)) : undefined,
    signal: options.signal,
  })

  if (!res.ok) {
    let envelope: ApiError = {
      code: `COMMON-0${res.status === 404 ? '404' : '500'}`,
      message: res.statusText || '请求失败',
      request_id: res.headers.get('X-Request-ID') ?? requestId,
    }
    try {
      const data = (await res.json()) as Partial<ApiError>
      if (data && typeof data.code === 'string' && typeof data.message === 'string') {
        envelope = {
          code: data.code,
          message: data.message,
          details: data.details,
          request_id: data.request_id ?? envelope.request_id,
        }
      }
    } catch {
      /* 非 JSON 错误体，保留默认信封 */
    }
    if (res.status === 401 || SESSION_EXPIRED_CODES.has(envelope.code)) {
      handleSessionExpired()
    }
    throw new ApiClientError(res.status, envelope)
  }

  const json = (await res.json()) as { data: unknown }
  const data = options.raw ? json.data : deserialize<unknown>(json.data)
  return data as T
}
