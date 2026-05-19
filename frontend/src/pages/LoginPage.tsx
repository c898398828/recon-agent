import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { toast } from 'sonner'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useAuthStore } from '@/stores/auth-store'

export default function LoginPage() {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [loading, setLoading] = useState(false)
  const login = useAuthStore((s) => s.login)
  const nav = useNavigate()

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault()
    setLoading(true)
    try {
      await login(username, password)
      toast.success('登录成功')
      nav('/dashboard')
    } catch (err: any) {
      toast.error(err.detail || '登录失败')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center bg-muted/30">
      <form onSubmit={onSubmit} className="w-96 bg-white p-8 rounded-lg shadow space-y-4">
        <h1 className="text-2xl font-bold">Recon Console</h1>
        <p className="text-sm text-muted-foreground">复核台 · 内部对账</p>
        <div className="space-y-2">
          <Label>用户名</Label>
          <Input value={username} onChange={(e) => setUsername(e.target.value)}
                 placeholder="alice / bob" required />
        </div>
        <div className="space-y-2">
          <Label>密码</Label>
          <Input type="password" value={password}
                 onChange={(e) => setPassword(e.target.value)} required />
        </div>
        <Button type="submit" disabled={loading} className="w-full">
          {loading ? '登录中…' : '登录'}
        </Button>
      </form>
    </div>
  )
}
