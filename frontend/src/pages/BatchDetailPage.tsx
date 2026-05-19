import { useParams } from 'react-router-dom'
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'

import { Card } from '@/components/ui/card'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { DiffTable, type ReconItem } from '@/components/DiffTable'
import { DiffDetailDrawer } from '@/components/DiffDetailDrawer'
import { StatusBadge } from '@/components/StatusBadge'
import { http } from '@/lib/http'

type Batch = { batch_id: string; status: string; started_at: string; summary: any }

export default function BatchDetailPage() {
  const { batchId = '' } = useParams()
  const [filter, setFilter] = useState<'all' | 'diff' | 'confirmed' | 'matched'>('diff')
  const [selected, setSelected] = useState<ReconItem | null>(null)

  const { data: batch } = useQuery({
    queryKey: ['batches', batchId],
    queryFn: () => http.get<Batch>(`/api/batches/${batchId}`),
  })

  const { data: recon } = useQuery({
    queryKey: ['recon', { batch_id: batchId, status: filter }],
    queryFn: () => {
      const q = filter === 'all'
        ? `batch_id=${batchId}&limit=200`
        : `batch_id=${batchId}&status=${filter}&limit=200`
      return http.get<{ items: ReconItem[]; total: number }>(`/api/recon?${q}`)
    },
  })

  return (
    <div>
      <div className="mb-4">
        <h1 className="text-xl font-bold font-mono">{batchId}</h1>
        {batch && (
          <div className="text-sm text-muted-foreground mt-1 flex gap-4">
            <span><StatusBadge status={batch.status} /></span>
            <span>{new Date(batch.started_at).toLocaleString('zh-CN')}</span>
            <span>匹配 {batch.summary?.matches_count ?? 0} · 差异 {batch.summary?.diffs_count ?? 0}</span>
          </div>
        )}
      </div>

      <Tabs value={filter} onValueChange={(v) => setFilter(v as any)} className="mb-4">
        <TabsList>
          <TabsTrigger value="diff">待复核</TabsTrigger>
          <TabsTrigger value="confirmed">已确认</TabsTrigger>
          <TabsTrigger value="matched">已匹配</TabsTrigger>
          <TabsTrigger value="all">全部</TabsTrigger>
        </TabsList>
      </Tabs>

      <Card>
        <DiffTable items={recon?.items ?? []} onRowClick={setSelected} />
      </Card>

      <DiffDetailDrawer recon={selected} open={!!selected} onClose={() => setSelected(null)} />
    </div>
  )
}
