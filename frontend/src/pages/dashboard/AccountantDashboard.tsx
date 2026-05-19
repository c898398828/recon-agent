import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'

import { Card } from '@/components/ui/card'
import { MetricCard } from '@/components/MetricCard'
import { DiffTypeTag } from '@/components/DiffTypeTag'
import { http } from '@/lib/http'

type Batch = { batch_id: string; status: string; summary: any }
type ReconList = { items: Array<{ recon_id: string; batch_id: string; diff_type: string | null; diff_amount: number | null }>; total: number }

export function AccountantDashboard() {
  const { data: batches } = useQuery({
    queryKey: ['batches', { limit: 1 }],
    queryFn: () => http.get<Batch[]>('/api/batches?limit=1'),
  })
  const latest = batches?.[0]

  const { data: diffs } = useQuery({
    queryKey: ['recon', { status: 'diff', limit: 10 }],
    queryFn: () => http.get<ReconList>('/api/recon?status=diff&limit=10'),
  })

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-3 gap-4">
        <MetricCard label="最新批次匹配率"
          value={latest?.summary
            ? `${Math.round(((latest.summary.matches_count ?? 0) /
                (latest.summary.matches_count + latest.summary.diffs_count) || 0) * 100)}%`
            : '—'}
          hint={latest ? latest.batch_id : '暂无批次'} />
        <MetricCard label="待复核差异" value={diffs?.total ?? '—'} hint="status=diff" />
        <MetricCard label="今天" value={new Date().toLocaleDateString('zh-CN')} />
      </div>

      <Card className="p-4">
        <h2 className="font-semibold mb-3">📋 待我复核 ({diffs?.total ?? 0})</h2>
        {diffs?.items.length === 0 && <div className="text-muted-foreground">暂无</div>}
        <div className="space-y-2">
          {diffs?.items.map((d) => (
            <Link to={`/batches/${d.batch_id}`} key={d.recon_id}
                  className="flex items-center justify-between p-3 rounded border hover:bg-muted/50">
              <div className="flex items-center gap-3">
                <span className="font-mono text-sm">{d.recon_id}</span>
                <DiffTypeTag type={d.diff_type} />
                {d.diff_amount && <span className="text-sm text-muted-foreground">¥{d.diff_amount}</span>}
              </div>
              <span className="text-xs text-muted-foreground">{d.batch_id}</span>
            </Link>
          ))}
        </div>
      </Card>
    </div>
  )
}
