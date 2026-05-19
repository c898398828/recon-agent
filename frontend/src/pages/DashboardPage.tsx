import { useAuthStore } from '@/stores/auth-store'
import { AccountantDashboard } from './dashboard/AccountantDashboard'
import { SupervisorDashboard } from './dashboard/SupervisorDashboard'

export default function DashboardPage() {
  const user = useAuthStore((s) => s.user)
  if (!user) return null
  return user.role === 'supervisor' ? <SupervisorDashboard /> : <AccountantDashboard />
}
