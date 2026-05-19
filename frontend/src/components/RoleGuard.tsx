import { useAuthStore } from '@/stores/auth-store'

export function RoleGuard({
  role, children,
}: { role: 'accountant' | 'supervisor'; children: React.ReactNode }) {
  const user = useAuthStore((s) => s.user)
  if (user?.role !== role) {
    return (
      <div className="p-8 text-center text-muted-foreground">
        403 — 该页面仅 {role === 'supervisor' ? '主管' : '会计'} 可见
      </div>
    )
  }
  return <>{children}</>
}
