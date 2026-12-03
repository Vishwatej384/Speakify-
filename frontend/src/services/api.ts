const TOKEN_KEY = 'speakify_token'

export function getStoredToken(): string | null {
  try {
    return typeof localStorage?.getItem === 'function' ? localStorage.getItem(TOKEN_KEY) : null
  } catch {
    return null
  }
}

export function setStoredToken(token: string | null): void {
  try {
    if (typeof localStorage?.setItem !== 'function') return
    if (token) {
      localStorage.setItem(TOKEN_KEY, token)
    } else {
      localStorage.removeItem(TOKEN_KEY)
    }
  } catch {
    // ignore storage errors
  }
}

export function getApiBaseUrl(): string {
  const configured = import.meta.env.VITE_API_BASE_URL as string | undefined
  if (!configured) return ''
  return configured.replace(/\/+$/, '')
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const token = getStoredToken()
  const headers = new Headers(options.headers || {})

  if (!(options.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  if (token && !headers.has('Authorization')) {
    headers.set('Authorization', `Bearer ${token}`)
  }

  const baseUrl = getApiBaseUrl()
  const url = path.startsWith('http://') || path.startsWith('https://') ? path : `${baseUrl}${path}`

  const res = await fetch(url, {
    ...options,
    headers,
  })

  if (!res.ok) {
    let message = `Request failed (${res.status})`
    try {
      const errBody = await res.json()
      if (errBody.detail) {
        message = typeof errBody.detail === 'string' ? errBody.detail : JSON.stringify(errBody.detail)
      }
    } catch {
      // keep fallback message
    }
    throw new Error(message)
  }

  if (res.status === 204) {
    return {} as T
  }
  return (await res.json()) as T
}

export async function issueWsTicket(
  scope: 'transcribe' | 'room' | 'media',
  resourceId?: string
): Promise<string> {
  const params = new URLSearchParams({ scope })
  if (resourceId) params.set('resource_id', resourceId)
  const res = await apiRequest<{ ticket: string }>(`/api/auth/ws-ticket?${params.toString()}`, {
    method: 'POST',
  })
  return res.ticket
}

export function getWsBaseUrl(): string {
  const configured = import.meta.env.VITE_WS_BASE_URL as string | undefined
  if (configured) return configured.replace(/\/+$/, '')
  const apiBase = getApiBaseUrl()
  if (apiBase) {
    return apiBase.replace(/^http:\/\//i, 'ws://').replace(/^https:\/\//i, 'wss://')
  }
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${proto}//${window.location.host}`
}
