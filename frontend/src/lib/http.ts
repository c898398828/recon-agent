const BASE = ''  // dev 通过 vite proxy,prod 同源

class HttpError extends Error {
  constructor(public status: number, public detail: string) { super(detail) }
}

function getToken(): string | null {
  return localStorage.getItem('token')
}

async function request<T = unknown>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' }
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`

  const r = await fetch(`${BASE}${path}`, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  })

  if (r.status === 401) {
    localStorage.removeItem('token')
    if (location.pathname !== '/login') location.href = '/login'
    throw new HttpError(401, 'unauthorized')
  }
  if (!r.ok) {
    const detail = (await r.json().catch(() => ({}))).detail ?? r.statusText
    throw new HttpError(r.status, detail)
  }
  // 处理 204 No Content
  if (r.status === 204) return undefined as T
  return r.json() as Promise<T>
}

export const http = {
  get:  <T = unknown>(path: string)             => request<T>('GET',  path),
  post: <T = unknown>(path: string, body?: any) => request<T>('POST', path, body),
  put:  <T = unknown>(path: string, body?: any) => request<T>('PUT',  path, body),
  del:  <T = unknown>(path: string)             => request<T>('DELETE', path),
}

export { HttpError }
