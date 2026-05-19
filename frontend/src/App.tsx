import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { Toaster } from 'sonner'
import { useEffect } from 'react'

import { useAuthStore } from '@/stores/auth-store'
import LoginPage from '@/pages/LoginPage'
import DashboardPage from '@/pages/DashboardPage'
import BatchListPage from '@/pages/BatchListPage'
import BatchDetailPage from '@/pages/BatchDetailPage'
import ApprovalsPage from '@/pages/ApprovalsPage'
import { AuthGuard } from '@/components/AuthGuard'
import { AppShell } from '@/components/AppShell'
import { RoleGuard } from '@/components/RoleGuard'

const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })

export default function App() {
  const hydrate = useAuthStore((s) => s.hydrate)
  useEffect(() => { void hydrate() }, [hydrate])

  return (
    <QueryClientProvider client={qc}>
      <BrowserRouter>
        <Toaster />
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route element={<AuthGuard><AppShell /></AuthGuard>}>
            <Route path="/" element={<Navigate to="/dashboard" replace />} />
            <Route path="/dashboard" element={<DashboardPage />} />
            <Route path="/batches" element={<BatchListPage />} />
            <Route path="/batches/:batchId" element={<BatchDetailPage />} />
            <Route path="/approvals" element={
              <RoleGuard role="supervisor"><ApprovalsPage /></RoleGuard>
            } />
          </Route>
          <Route path="*" element={<div className="p-8">404</div>} />
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  )
}
