import { create } from 'zustand'
import { http } from '@/lib/http'

export type User = { id: string; name: string; role: 'accountant' | 'supervisor' }

interface AuthState {
  user: User | null
  token: string | null
  hydrate: () => Promise<void>
  login: (username: string, password: string) => Promise<User>
  logout: () => void
}

export const useAuthStore = create<AuthState>((set, get) => ({
  user: null,
  token: localStorage.getItem('token'),

  hydrate: async () => {
    const token = localStorage.getItem('token')
    if (!token) return
    try {
      const user = await http.get<User>('/api/auth/me')
      set({ user, token })
    } catch {
      localStorage.removeItem('token')
      set({ user: null, token: null })
    }
  },

  login: async (username, password) => {
    const { token, user } = await http.post<{ token: string; user: User }>(
      '/api/auth/login', { username, password },
    )
    localStorage.setItem('token', token)
    set({ user, token })
    return user
  },

  logout: () => {
    localStorage.removeItem('token')
    set({ user: null, token: null })
  },
}))
