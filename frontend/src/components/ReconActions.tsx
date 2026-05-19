import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { http } from '@/lib/http'

type Props = {
  reconId: string
  diffAmount: number | null
  onClose: () => void
}

export function ReconActions({ reconId, diffAmount, onClose }: Props) {
  const [note, setNote] = useState('')
  const qc = useQueryClient()

  const confirm = useMutation({
    mutationFn: () => http.post<{ status: string; approval_id?: string; reason?: string }>(
      `/api/recon/${reconId}/confirm`,
      { amount: diffAmount ?? 0, note },
    ),
    onSuccess: (data) => {
      if (data.status === 'pending_approval') {
        toast.info(`已提交主管审批 (ID: ${data.approval_id?.slice(0, 8)}…)`,
                   { description: data.reason })
      } else {
        toast.success('已确认')
      }
      qc.invalidateQueries({ queryKey: ['recon'] })
      qc.invalidateQueries({ queryKey: ['approvals'] })
      onClose()
    },
    onError: (e: any) => toast.error(e.detail || '操作失败'),
  })

  const reject = useMutation({
    mutationFn: () => http.post(`/api/recon/${reconId}/reject`, { note }),
    onSuccess: () => {
      toast.success('已拒绝')
      qc.invalidateQueries({ queryKey: ['recon'] })
      onClose()
    },
    onError: (e: any) => toast.error(e.detail || '操作失败'),
  })

  return (
    <div className="space-y-4">
      <div className="space-y-2">
        <Label>备注</Label>
        <Input value={note} onChange={(e) => setNote(e.target.value)}
               placeholder="可选,审计留痕" />
      </div>
      <div className="flex gap-2">
        <Button onClick={() => confirm.mutate()} disabled={confirm.isPending}>
          {confirm.isPending ? '提交中…' : '确认'}
        </Button>
        <Button variant="outline" onClick={() => reject.mutate()}
                disabled={reject.isPending}>
          {reject.isPending ? '提交中…' : '拒绝'}
        </Button>
        <Button variant="ghost" onClick={onClose}>取消</Button>
      </div>
      {(diffAmount ?? 0) >= 10000 && (
        <div className="text-xs text-amber-700 bg-amber-50 p-2 rounded">
          ⚠ 金额 ≥ 1 万元,需主管二级审批
        </div>
      )}
    </div>
  )
}
