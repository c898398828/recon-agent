import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'

import { Card } from '@/components/ui/card'
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from '@/components/ui/table'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { StatusBadge } from '@/components/StatusBadge'
import {
  ApprovalDecisionDialog, type Approval,
} from '@/components/ApprovalDecisionDialog'
import { http } from '@/lib/http'

export default function ApprovalsPage() {
  const [status_, setStatus] = useState<'pending' | 'approved' | 'denied'>('pending')
  const [selected, setSelected] = useState<Approval | null>(null)

  const { data: items } = useQuery({
    queryKey: ['approvals', { status: status_ }],
    queryFn: () => http.get<Approval[]>(`/api/approvals?status=${status_}`),
  })

  return (
    <div>
      <h1 className="text-xl font-bold mb-4">审批队列</h1>

      <Tabs value={status_} onValueChange={(v) => setStatus(v as any)} className="mb-4">
        <TabsList>
          <TabsTrigger value="pending">待审批</TabsTrigger>
          <TabsTrigger value="approved">已批准</TabsTrigger>
          <TabsTrigger value="denied">已拒绝</TabsTrigger>
        </TabsList>
      </Tabs>

      <Card>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>工具</TableHead>
              <TableHead>Recon ID</TableHead>
              <TableHead>申请人</TableHead>
              <TableHead>申请时间</TableHead>
              <TableHead>状态</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {items?.length === 0 && (
              <TableRow>
                <TableCell colSpan={5} className="text-center text-muted-foreground">暂无</TableCell>
              </TableRow>
            )}
            {items?.map((a) => (
              <TableRow key={a.id} className="cursor-pointer hover:bg-muted/50"
                        onClick={() => status_ === 'pending' && setSelected(a)}>
                <TableCell className="font-medium">{a.tool_name}</TableCell>
                <TableCell className="font-mono text-sm">{a.recon_id ?? '—'}</TableCell>
                <TableCell>{a.requested_by}</TableCell>
                <TableCell>{new Date(a.requested_at).toLocaleString('zh-CN')}</TableCell>
                <TableCell><StatusBadge status={status_} /></TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Card>

      <ApprovalDecisionDialog approval={selected} open={!!selected}
                              onClose={() => setSelected(null)} />
    </div>
  )
}
