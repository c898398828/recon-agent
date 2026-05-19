import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { Toaster } from 'sonner'
import { useEffect } from 'react'
import { useAuthStore } from '@/stores/auth-store'
import LoginPage from '@/pages/LoginPage'
import { AuthGuard } from '@/components/AuthGuard'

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
          <Route path="/" element={<Navigate to="/dashboard" replace />} />
          <Route path="/dashboard" element={
            <AuthGuard><div className="p-8">Dashboard (TODO 2.6)</div></AuthGuard>
          } />
          <Route path="*" element={<div className="p-8">404</div>} />
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  )
}
