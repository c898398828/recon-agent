import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'

import { Card } from '@/components/ui/card'
import { MetricCard } from '@/components/MetricCard'
import { http } from '@/lib/http'

type Approval = {
  id: string; recon_id: string | null; tool_name: string;
  requested_by: string; requested_at: string; status: string;
}

export function SupervisorDashboard() {
  const { data: pending } = useQuery({
    queryKey: ['approvals', { status: 'pending' }],
    queryFn: () => http.get<Approval[]>('/api/approvals?status=pending'),
  })

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-3 gap-4">
        <MetricCard label="待我审批" value={pending?.length ?? 0} />
        <MetricCard label="今日已处理" value="—" hint="post-MVP 统计" />
        <MetricCard label="今天" value={new Date().toLocaleDateString('zh-CN')} />
      </div>

      <Card className="p-4">
        <h2 className="font-semibold mb-3">📥 待我审批 ({pending?.length ?? 0})</h2>
        {pending?.length === 0 && <div className="text-muted-foreground">暂无</div>}
        <div className="space-y-2">
          {pending?.map((a) => (
            <Link to={`/approvals`} key={a.id}
                  className="flex items-center justify-between p-3 rounded border hover:bg-muted/50">
              <div>
                <span className="font-medium">{a.tool_name}</span>
                {a.recon_id && <span className="ml-2 text-sm font-mono">{a.recon_id}</span>}
              </div>
              <div className="text-xs text-muted-foreground">
                由 {a.requested_by} · {new Date(a.requested_at).toLocaleString('zh-CN')}
              </div>
            </Link>
          ))}
        </div>
      </Card>
    </div>
  )
}
