import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { LogOut, MessageSquare, Wallet, ClipboardCheck, Inbox } from 'lucide-react'

import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { useAuthStore } from '@/stores/auth-store'
import { useUiStore } from '@/stores/ui-store'

export function AppShell() {
  const { user, logout } = useAuthStore()
  const setChatOpen = useUiStore((s) => s.setChatDrawerOpen)
  const nav = useNavigate()

  function doLogout() {
    logout()
    nav('/login')
  }

  if (!user) return null

  const isSupervisor = user.role === 'supervisor'

  return (
    <div className="min-h-screen">
      <header className="bg-white border-b">
        <div className="max-w-7xl mx-auto px-6 h-14 flex items-center justify-between">
          <div className="flex items-center gap-6">
            <span className="font-bold">Recon Console</span>
            <nav className="flex gap-3 text-sm">
              <NavLink to="/dashboard" className={({isActive}) =>
                `px-2 py-1 rounded ${isActive ? 'bg-muted font-medium' : 'hover:bg-muted/50'}`
              }>
                <Wallet className="inline w-4 h-4 mr-1" /> Dashboard
              </NavLink>
              <NavLink to="/batches" className={({isActive}) =>
                `px-2 py-1 rounded ${isActive ? 'bg-muted font-medium' : 'hover:bg-muted/50'}`
              }>
                <ClipboardCheck className="inline w-4 h-4 mr-1" /> 批次
              </NavLink>
              {isSupervisor && (
                <NavLink to="/approvals" className={({isActive}) =>
                  `px-2 py-1 rounded ${isActive ? 'bg-muted font-medium' : 'hover:bg-muted/50'}`
                }>
                  <Inbox className="inline w-4 h-4 mr-1" /> 待审批
                </NavLink>
              )}
            </nav>
          </div>
          <div className="flex items-center gap-3">
            <Badge variant={isSupervisor ? 'default' : 'secondary'}>
              {user.role === 'accountant' ? '会计' : '主管'}
            </Badge>
            <span className="text-sm">{user.name}</span>
            <Button variant="ghost" size="sm" onClick={doLogout}>
              <LogOut className="w-4 h-4 mr-1" /> 登出
            </Button>
          </div>
        </div>
      </header>

      <main className="max-w-7xl mx-auto px-6 py-8">
        <Outlet />
      </main>

      {/* 浮动 AI 对话按钮 — Phase 3 接入实际 drawer */}
      <button
        onClick={() => setChatOpen(true)}
        className="fixed bottom-6 right-6 w-14 h-14 rounded-full bg-primary text-primary-foreground shadow-lg flex items-center justify-center hover:scale-105 transition"
        aria-label="打开 AI 对话"
      >
        <MessageSquare className="w-6 h-6" />
      </button>
    </div>
  )
}
