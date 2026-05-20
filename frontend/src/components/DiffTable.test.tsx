import { describe, it, expect, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { DiffTable, type ReconItem } from '@/components/DiffTable'

const rows: ReconItem[] = [
  { recon_id: 'r-1', status: 'diff', diff_type: 'AMOUNT',
    diff_amount: 12000, confidence: 0.88,
    biz_keys: [], entry_ids: [], reviewed_by: null },
  { recon_id: 'r-2', status: 'confirmed', diff_type: 'TIMING',
    diff_amount: null, confidence: null,
    biz_keys: [], entry_ids: [], reviewed_by: 'bob' },
]

describe('DiffTable', () => {
  it('渲染表头 + 每行单元格', () => {
    render(<DiffTable items={rows} onRowClick={() => {}} />)
    expect(screen.getByText('Recon ID')).toBeInTheDocument()
    expect(screen.getByText('r-1')).toBeInTheDocument()
    expect(screen.getByText('r-2')).toBeInTheDocument()
  })

  it('金额展示:有值带 ¥ 前缀,无值 —', () => {
    render(<DiffTable items={rows} onRowClick={() => {}} />)
    expect(screen.getByText('¥12000')).toBeInTheDocument()
    const cells = screen.getAllByText('—')
    expect(cells.length).toBeGreaterThanOrEqual(2)
  })

  it('置信度:有值保留 2 位小数', () => {
    render(<DiffTable items={rows} onRowClick={() => {}} />)
    expect(screen.getByText('0.88')).toBeInTheDocument()
  })

  it('复核人:有值显示用户名,无值 —', () => {
    render(<DiffTable items={rows} onRowClick={() => {}} />)
    expect(screen.getByText('bob')).toBeInTheDocument()
  })

  it('点 row 触发 onRowClick 传完整 rowData', async () => {
    const onClick = vi.fn()
    render(<DiffTable items={rows} onRowClick={onClick} />)
    const user = userEvent.setup()
    await user.click(screen.getByText('r-1'))
    expect(onClick).toHaveBeenCalledOnce()
    expect(onClick).toHaveBeenCalledWith(rows[0])
  })

  it('空数组:只有表头,无 row', () => {
    render(<DiffTable items={[]} onRowClick={() => {}} />)
    expect(screen.getByText('Recon ID')).toBeInTheDocument()
    expect(screen.queryByText('r-1')).not.toBeInTheDocument()
  })
})
