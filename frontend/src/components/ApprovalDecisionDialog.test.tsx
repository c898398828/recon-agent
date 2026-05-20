import { describe, it, expect, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { toast } from 'sonner'

import { ApprovalDecisionDialog, type Approval } from '@/components/ApprovalDecisionDialog'
import { http } from '@/lib/http'

vi.mock('@/lib/http', () => ({ http: { post: vi.fn(), get: vi.fn() } }))
vi.mock('sonner', () => ({
  toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() },
}))

const sample: Approval = {
  id: 'app-xyz', recon_id: null, tool_name: 'batch_confirm',
  tool_input: { max_count: 10, filter: { batch_id: 'demo' } },
  requested_by: 'alice', requested_at: '2026-05-19T10:44:30Z',
}

function renderWith(node: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}>{node}</QueryClientProvider>)
}

describe('ApprovalDecisionDialog', () => {
  it('approval=null:不渲染', () => {
    const { container } = renderWith(
      <ApprovalDecisionDialog approval={null} open onClose={() => {}} />,
    )
    expect(container.firstChild).toBeNull()
  })

  it('open:展示 tool 名 + 申请人 + JSON 参数', () => {
    renderWith(<ApprovalDecisionDialog approval={sample} open onClose={() => {}} />)
    expect(screen.getByText(/batch_confirm/)).toBeInTheDocument()
    expect(screen.getByText(/alice/)).toBeInTheDocument()
    expect(screen.getByText(/max_count/)).toBeInTheDocument()
    expect(screen.getByText(/demo/)).toBeInTheDocument()
  })

  it('批准:POST decide{approved:true} + 成功 toast + onClose', async () => {
    vi.mocked(http.post).mockResolvedValueOnce({})
    const onClose = vi.fn()
    renderWith(<ApprovalDecisionDialog approval={sample} open onClose={onClose} />)
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: '批准' }))
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith('已批准'))
    expect(http.post).toHaveBeenCalledWith('/api/approvals/app-xyz/decide',
      { approved: true, note: '' })
    expect(onClose).toHaveBeenCalled()
  })

  it('拒绝:POST decide{approved:false} + 拒绝 toast', async () => {
    vi.mocked(http.post).mockResolvedValueOnce({})
    renderWith(<ApprovalDecisionDialog approval={sample} open onClose={() => {}} />)
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: '拒绝' }))
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith('已拒绝'))
    expect(http.post).toHaveBeenCalledWith('/api/approvals/app-xyz/decide',
      { approved: false, note: '' })
  })

  it('备注会带到 decide body', async () => {
    vi.mocked(http.post).mockResolvedValueOnce({})
    renderWith(<ApprovalDecisionDialog approval={sample} open onClose={() => {}} />)
    const user = userEvent.setup()
    await user.type(screen.getByPlaceholderText('可选'), '主管放行')
    await user.click(screen.getByRole('button', { name: '批准' }))
    await waitFor(() =>
      expect(http.post).toHaveBeenCalledWith('/api/approvals/app-xyz/decide',
        { approved: true, note: '主管放行' }),
    )
  })

  it('decide 失败:红色 toast detail', async () => {
    vi.mocked(http.post).mockRejectedValueOnce({ detail: '已被其他主管处理' })
    renderWith(<ApprovalDecisionDialog approval={sample} open onClose={() => {}} />)
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: '批准' }))
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('已被其他主管处理'))
  })
})
