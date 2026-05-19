import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'

import { Card } from '@/components/ui/card'
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from '@/components/ui/table'
import { StatusBadge } from '@/components/StatusBadge'
import { http } from '@/lib/http'

type Batch = {
  batch_id: string; status: string; started_at: string;
  finished_at: string | null; summary: any; trigger_type: string;
}

export default function BatchListPage() {
  const { data: batches, isLoading } = useQuery({
    queryKey: ['batches', { limit: 50 }],
    queryFn: () => http.get<Batch[]>('/api/batches?limit=50'),
  })

  return (
    <div>
      <h1 className="text-xl font-bold mb-4">对账批次</h1>
      <Card>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Batch ID</TableHead>
              <TableHead>状态</TableHead>
              <TableHead>开始时间</TableHead>
              <TableHead>匹配 / 差异</TableHead>
              <TableHead>触发方式</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {isLoading && <TableRow><TableCell colSpan={5}>加载中…</TableCell></TableRow>}
            {batches?.map((b) => (
              <TableRow key={b.batch_id} className="cursor-pointer hover:bg-muted/50"
                        onClick={() => location.href = `/batches/${b.batch_id}`}>
                <TableCell className="font-mono">
                  <Link to={`/batches/${b.batch_id}`}>{b.batch_id}</Link>
                </TableCell>
                <TableCell><StatusBadge status={b.status} /></TableCell>
                <TableCell>{new Date(b.started_at).toLocaleString('zh-CN')}</TableCell>
                <TableCell>
                  {b.summary?.matches_count ?? 0} / {b.summary?.diffs_count ?? 0}
                </TableCell>
                <TableCell className="text-muted-foreground">{b.trigger_type}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Card>
    </div>
  )
}
