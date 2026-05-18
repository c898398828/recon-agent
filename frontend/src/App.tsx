import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { Toaster } from 'sonner'
import { useEffect } from 'react'
import { useAuthStore } from '@/stores/auth-store'

const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })

export default function App() {
  const hydrate = useAuthStore((s) => s.hydrate)
  useEffect(() => { void hydrate() }, [hydrate])

  return (
    <QueryClientProvider client={qc}>
      <BrowserRouter>
        <Toaster />
        <Routes>
          <Route path="/" element={<Navigate to="/dashboard" replace />} />
          <Route path="/login" element={<div>Login Page (TODO Task 2.4)</div>} />
          <Route path="/dashboard" element={<div>Dashboard (TODO)</div>} />
          <Route path="*" element={<div>404</div>} />
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  )
}
