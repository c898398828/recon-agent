import { describe, it, expect, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { toast } from 'sonner'

import { ReconActions } from '@/components/ReconActions'
import { http } from '@/lib/http'

vi.mock('@/lib/http', () => ({ http: { post: vi.fn(), get: vi.fn() } }))
vi.mock('sonner', () => ({
  toast: { success: vi.fn(), info: vi.fn(), error: vi.fn() },
}))

function renderWith(node: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}>{node}</QueryClientProvider>)
}

describe('ReconActions', () => {
  it('确认成功:POST confirm + 绿色 toast + onClose', async () => {
    vi.mocked(http.post).mockResolvedValueOnce({ status: 'confirmed' })
    const onClose = vi.fn()
    renderWith(<ReconActions reconId="r-1" diffAmount={100} onClose={onClose} />)
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: '确认' }))
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith('已确认'))
    expect(http.post).toHaveBeenCalledWith('/api/recon/r-1/confirm',
      { amount: 100, note: '' })
    expect(onClose).toHaveBeenCalled()
  })

  it('大额确认返 pending_approval:info toast 带 approval_id', async () => {
    vi.mocked(http.post).mockResolvedValueOnce({
      status: 'pending_approval', approval_id: 'abc12345-def',
      reason: '超过 1 万元',
    })
    renderWith(<ReconActions reconId="r-2" diffAmount={20000} onClose={() => {}} />)
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: '确认' }))
    await waitFor(() => expect(toast.info).toHaveBeenCalled())
    const call = vi.mocked(toast.info).mock.calls[0]
    expect(call[0]).toContain('abc12345')
    expect((call[1] as any).description).toBe('超过 1 万元')
  })

  it('备注 input 会传到 confirm body', async () => {
    vi.mocked(http.post).mockResolvedValueOnce({ status: 'confirmed' })
    renderWith(<ReconActions reconId="r-3" diffAmount={50} onClose={() => {}} />)
    const user = userEvent.setup()
    await user.type(screen.getByPlaceholderText(/审计留痕/), 'check ok')
    await user.click(screen.getByRole('button', { name: '确认' }))
    await waitFor(() =>
      expect(http.post).toHaveBeenCalledWith('/api/recon/r-3/confirm',
        { amount: 50, note: 'check ok' }),
    )
  })

  it('拒绝:POST reject + toast', async () => {
    vi.mocked(http.post).mockResolvedValueOnce({})
    const onClose = vi.fn()
    renderWith(<ReconActions reconId="r-4" diffAmount={0} onClose={onClose} />)
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: '拒绝' }))
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith('已拒绝'))
    expect(http.post).toHaveBeenCalledWith('/api/recon/r-4/reject', { note: '' })
    expect(onClose).toHaveBeenCalled()
  })

  it('接口失败:红色 toast 显示 detail', async () => {
    vi.mocked(http.post).mockRejectedValueOnce({ detail: '权限不足' })
    renderWith(<ReconActions reconId="r-5" diffAmount={0} onClose={() => {}} />)
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: '确认' }))
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('权限不足'))
  })

  it('金额 ≥ 1 万显示主管审批提示', () => {
    renderWith(<ReconActions reconId="r-6" diffAmount={15000} onClose={() => {}} />)
    expect(screen.getByText(/需主管二级审批/)).toBeInTheDocument()
  })

  it('金额 < 1 万不显示提示', () => {
    renderWith(<ReconActions reconId="r-7" diffAmount={9999} onClose={() => {}} />)
    expect(screen.queryByText(/需主管二级审批/)).not.toBeInTheDocument()
  })

  it('取消:仅调 onClose,不发请求', async () => {
    const onClose = vi.fn()
    renderWith(<ReconActions reconId="r-8" diffAmount={0} onClose={onClose} />)
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: '取消' }))
    expect(onClose).toHaveBeenCalled()
    expect(http.post).not.toHaveBeenCalled()
  })
})
