import { describe, it, expect, vi, beforeEach } from 'vitest'
import { http, HttpError } from '@/lib/http'

function mockFetch(status: number, body: unknown = {}, statusText = '') {
  return vi.fn().mockResolvedValue({
    status, ok: status >= 200 && status < 300, statusText,
    json: async () => body,
  })
}

describe('http client', () => {
  beforeEach(() => {
    Object.defineProperty(window, 'location', {
      writable: true, value: { pathname: '/dashboard', href: '/dashboard' },
    })
  })

  it('GET 成功返 JSON', async () => {
    global.fetch = mockFetch(200, { items: [1, 2] }) as any
    const r = await http.get<{ items: number[] }>('/api/x')
    expect(r).toEqual({ items: [1, 2] })
    const call = vi.mocked(global.fetch).mock.calls[0]
    expect(call[0]).toBe('/api/x')
    expect((call[1] as any).method).toBe('GET')
  })

  it('有 token:Authorization Bearer 注入', async () => {
    localStorage.setItem('token', 'jwt123')
    global.fetch = mockFetch(200, {}) as any
    await http.get('/api/me')
    const headers = (vi.mocked(global.fetch).mock.calls[0][1] as any).headers
    expect(headers.Authorization).toBe('Bearer jwt123')
  })

  it('无 token:不带 Authorization', async () => {
    global.fetch = mockFetch(200, {}) as any
    await http.get('/api/x')
    const headers = (vi.mocked(global.fetch).mock.calls[0][1] as any).headers
    expect(headers.Authorization).toBeUndefined()
  })

  it('POST 序列化 body', async () => {
    global.fetch = mockFetch(200, { ok: true }) as any
    await http.post('/api/login', { username: 'a', password: 'b' })
    const init = vi.mocked(global.fetch).mock.calls[0][1] as any
    expect(init.method).toBe('POST')
    expect(init.body).toBe(JSON.stringify({ username: 'a', password: 'b' }))
    expect(init.headers['Content-Type']).toBe('application/json')
  })

  it('401 清 token 并跳 /login', async () => {
    localStorage.setItem('token', 'expired')
    global.fetch = mockFetch(401, { detail: 'unauthorized' }) as any
    await expect(http.get('/api/me')).rejects.toBeInstanceOf(HttpError)
    expect(localStorage.getItem('token')).toBeNull()
    expect(window.location.href).toBe('/login')
  })

  it('401 在 /login 页时不重复跳转', async () => {
    Object.defineProperty(window, 'location', {
      writable: true, value: { pathname: '/login', href: '/login' },
    })
    global.fetch = mockFetch(401, {}) as any
    await expect(http.post('/api/auth/login', {})).rejects.toBeInstanceOf(HttpError)
    expect(window.location.href).toBe('/login')
  })

  it('400 抛 HttpError 带 detail', async () => {
    global.fetch = mockFetch(400, { detail: 'bad' }, 'Bad') as any
    try {
      await http.post('/api/x', {})
      expect.fail('should throw')
    } catch (e) {
      expect(e).toBeInstanceOf(HttpError)
      expect((e as HttpError).status).toBe(400)
      expect((e as HttpError).detail).toBe('bad')
    }
  })

  it('500 无 JSON body 回退 statusText', async () => {
    global.fetch = vi.fn().mockResolvedValue({
      status: 500, ok: false, statusText: 'Internal',
      json: async () => { throw new Error('not json') },
    }) as any
    try { await http.get('/api/x'); expect.fail() }
    catch (e) { expect((e as HttpError).detail).toBe('Internal') }
  })

  it('204 No Content 返 undefined 不解 JSON', async () => {
    const fn = vi.fn().mockResolvedValue({
      status: 204, ok: true, statusText: '',
      json: async () => { throw new Error('should not be called') },
    })
    global.fetch = fn as any
    const r = await http.del('/api/x')
    expect(r).toBeUndefined()
  })
})
