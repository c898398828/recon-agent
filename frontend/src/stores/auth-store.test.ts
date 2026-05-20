import { describe, it, expect, vi, beforeEach } from 'vitest'
import { useAuthStore } from '@/stores/auth-store'
import { http } from '@/lib/http'

vi.mock('@/lib/http', () => ({ http: { get: vi.fn(), post: vi.fn() } }))

const alice = { id: 'alice', name: 'Alice', role: 'accountant' as const }

describe('useAuthStore', () => {
  beforeEach(() => {
    useAuthStore.setState({ user: null, token: null })
  })

  it('login 成功:存 token + 设 user', async () => {
    vi.mocked(http.post).mockResolvedValueOnce({ token: 'tok123', user: alice })
    const u = await useAuthStore.getState().login('alice', 'pw')
    expect(u).toEqual(alice)
    expect(localStorage.getItem('token')).toBe('tok123')
    expect(useAuthStore.getState().user).toEqual(alice)
    expect(useAuthStore.getState().token).toBe('tok123')
    expect(http.post).toHaveBeenCalledWith('/api/auth/login',
      { username: 'alice', password: 'pw' })
  })

  it('login 失败:不 set user,不写 token', async () => {
    vi.mocked(http.post).mockRejectedValueOnce(new Error('401'))
    await expect(useAuthStore.getState().login('alice', 'wrong')).rejects.toThrow('401')
    expect(localStorage.getItem('token')).toBeNull()
    expect(useAuthStore.getState().user).toBeNull()
  })

  it('logout:清 user + token + localStorage', () => {
    localStorage.setItem('token', 'tok')
    useAuthStore.setState({ user: alice, token: 'tok' })
    useAuthStore.getState().logout()
    expect(localStorage.getItem('token')).toBeNull()
    expect(useAuthStore.getState().user).toBeNull()
    expect(useAuthStore.getState().token).toBeNull()
  })

  it('hydrate 有 token:GET /me 成功就设 user', async () => {
    localStorage.setItem('token', 'tok')
    vi.mocked(http.get).mockResolvedValueOnce(alice)
    await useAuthStore.getState().hydrate()
    expect(useAuthStore.getState().user).toEqual(alice)
    expect(useAuthStore.getState().token).toBe('tok')
  })

  it('hydrate 无 token:不调 /me', async () => {
    await useAuthStore.getState().hydrate()
    expect(http.get).not.toHaveBeenCalled()
    expect(useAuthStore.getState().user).toBeNull()
  })

  it('hydrate /me 失败:清掉 token (token 过期场景)', async () => {
    localStorage.setItem('token', 'expired')
    vi.mocked(http.get).mockRejectedValueOnce(new Error('401'))
    await useAuthStore.getState().hydrate()
    expect(localStorage.getItem('token')).toBeNull()
    expect(useAuthStore.getState().user).toBeNull()
    expect(useAuthStore.getState().token).toBeNull()
  })
})
