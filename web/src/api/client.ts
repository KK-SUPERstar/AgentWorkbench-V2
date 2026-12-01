const bootstrap = typeof window !== 'undefined' ? window.__AW_BOOTSTRAP__ : undefined

export const isDev = import.meta.env.DEV
/** Dev goes through Vite proxy (/api → backend); production is same-origin. */
export const apiBase = isDev ? '/api' : ''

export function getToken(): string {
  return (
    bootstrap?.token ||
    (import.meta.env.VITE_AW_TOKEN as string | undefined) ||
    (isDev ? 'dev-token' : '')
  )
}

export function wsUrl(): string {
  if (typeof window === 'undefined') return ''
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  const path = isDev ? '/api/events' : '/events'
  const token = encodeURIComponent(getToken())
  return `${proto}//${window.location.host}${path}?token=${token}`
}

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly traceId?: string

  constructor(status: number, code: string, message: string, traceId?: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.traceId = traceId
  }
}

export function newTraceId() {
  const bytes = new Uint8Array(8)
  crypto.getRandomValues(bytes)
  return `tr_${Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('')}`
}

type Query = Record<string, string | number | boolean | null | undefined>

interface RequestOptions {
  query?: Query
  body?: unknown
  timeout?: number
  signal?: AbortSignal
  method?: string
}

function buildUrl(path: string, query?: Query) {
  const url = `${apiBase}${path}`
  if (!query) return url
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === null || value === '') continue
    params.set(key, String(value))
  }
  const qs = params.toString()
  return qs ? `${url}?${qs}` : url
}

export async function request<T = unknown>(path: string, options: RequestOptions = {}): Promise<T> {
  const method = options.method ?? 'GET'
  const traceId = newTraceId()
  const timeout = options.timeout ?? (method === 'POST' || method === 'PUT' || method === 'PATCH' ? 60_000 : 30_000)
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(new DOMException('timeout', 'TimeoutError')), timeout)
  const onAbort = () => controller.abort(options.signal?.reason)
  options.signal?.addEventListener('abort', onAbort, { once: true })
  const headers: Record<string, string> = {
    Authorization: `Bearer ${getToken()}`,
    'X-Trace-Id': traceId,
    Accept: 'application/json',
  }
  let payload: string | undefined
  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json'
    payload = JSON.stringify(options.body)
  }
  try {
    const response = await fetch(buildUrl(path, options.query), {
      method,
      headers,
      body: payload,
      signal: controller.signal,
    })
    const text = await response.text()
    let decoded: unknown = null
    if (text) {
      try {
        decoded = JSON.parse(text)
      } catch {
        decoded = text
      }
    }
    const responseTrace = response.headers.get('x-trace-id') || traceId
    if (!response.ok) {
      const error =
        decoded && typeof decoded === 'object' && 'error' in decoded
          ? ((decoded as { error?: Record<string, unknown> }).error ?? {})
          : {}
      throw new ApiError(
        response.status,
        String(error.code ?? `http_${response.status}`),
        String(error.message ?? text ?? response.statusText),
        String(error.trace_id ?? responseTrace),
      )
    }
    return decoded as T
  } finally {
    clearTimeout(timer)
    options.signal?.removeEventListener('abort', onAbort)
  }
}

export const http = {
  get: <T = unknown>(path: string, query?: Query, timeout?: number) =>
    request<T>(path, { query, timeout }),
  post: <T = unknown>(path: string, body?: unknown, query?: Query, timeout?: number) =>
    request<T>(path, { method: 'POST', body, query, timeout }),
  put: <T = unknown>(path: string, body?: unknown) => request<T>(path, { method: 'PUT', body }),
  patch: <T = unknown>(path: string, body?: unknown) => request<T>(path, { method: 'PATCH', body }),
  del: <T = unknown>(path: string, query?: Query) => request<T>(path, { method: 'DELETE', query }),
}

export async function checkHealth(timeout = 5000) {
  try {
    return await http.get<{ status: string; version?: string; pid?: number }>('/system/health', undefined, timeout)
  } catch {
    return null
  }
}
