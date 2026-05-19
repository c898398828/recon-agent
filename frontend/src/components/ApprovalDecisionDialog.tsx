import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'

import {
  Dialog, DialogContent, DialogDescription, DialogFooter,
  DialogHeader, DialogTitle,
} from '@/components/ui/dialog'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { http } from '@/lib/http'

export type Approval = {
  id: string; recon_id: string | null; tool_name: string;
  tool_input: any; requested_by: string; requested_at: string;
}

type Props = {
  approval: Approval | null
  open: boolean
  onClose: () => void
}

export function ApprovalDecisionDialog({ approval, open, onClose }: Props) {
  const [note, setNote] = useState('')
  const qc = useQueryClient()

  const decide = useMutation({
    mutationFn: (approved: boolean) =>
      http.post(`/api/approvals/${approval!.id}/decide`, { approved, note }),
    onSuccess: (_, approved) => {
      toast.success(approved ? '已批准' : '已拒绝')
      qc.invalidateQueries({ queryKey: ['approvals'] })
      qc.invalidateQueries({ queryKey: ['recon'] })
      onClose()
      setNote('')
    },
    onError: (e: any) => toast.error(e.detail || '操作失败'),
  })

  if (!approval) return null

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>审批 — {approval.tool_name}</DialogTitle>
          <DialogDescription>
            由 {approval.requested_by} 于{' '}
            {new Date(approval.requested_at).toLocaleString('zh-CN')} 提交
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-2">
          <Label>工具参数</Label>
          <pre className="text-xs bg-muted p-3 rounded overflow-auto max-h-40">
            {JSON.stringify(approval.tool_input, null, 2)}
          </pre>
        </div>

        <div className="space-y-2 mt-3">
          <Label>审批意见</Label>
          <Input value={note} onChange={(e) => setNote(e.target.value)}
                 placeholder="可选" />
        </div>

        <DialogFooter className="gap-2 mt-4">
          <Button variant="outline" onClick={() => decide.mutate(false)}
                  disabled={decide.isPending}>拒绝</Button>
          <Button onClick={() => decide.mutate(true)}
                  disabled={decide.isPending}>批准</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
