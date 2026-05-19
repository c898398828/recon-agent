import { Navigate } from 'react-router-dom'
import { useAuthStore } from '@/stores/auth-store'

export function AuthGuard({ children }: { children: React.ReactNode }) {
  const { user, token } = useAuthStore()
  // token 在但 user 未 hydrate 完(刚刷新页面)— 显示 loading
  if (token && !user) return <div className="p-8">Loading...</div>
  // 没 token = 跳登录
  if (!token) return <Navigate to="/login" replace />
  return <>{children}</>
}
