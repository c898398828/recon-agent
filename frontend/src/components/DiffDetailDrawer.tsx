import {
  Sheet, SheetContent, SheetHeader, SheetTitle, SheetDescription,
} from '@/components/ui/sheet'
import { DiffTypeTag } from '@/components/DiffTypeTag'
import { StatusBadge } from '@/components/StatusBadge'
import { ReconActions } from '@/components/ReconActions'
import type { ReconItem } from './DiffTable'

type Props = {
  recon: ReconItem | null
  open: boolean
  onClose: () => void
}

export function DiffDetailDrawer({ recon, open, onClose }: Props) {
  if (!recon) return null
  const canAct = recon.status === 'diff'

  return (
    <Sheet open={open} onOpenChange={(o) => !o && onClose()}>
      <SheetContent className="sm:max-w-[480px] overflow-y-auto">
        <SheetHeader>
          <SheetTitle className="font-mono">{recon.recon_id}</SheetTitle>
          <SheetDescription>差异详情</SheetDescription>
        </SheetHeader>
        <div className="space-y-4 mt-4">
          <Field label="状态"><StatusBadge status={recon.status} /></Field>
          <Field label="差异类型"><DiffTypeTag type={recon.diff_type} /></Field>
          <Field label="差异金额">{recon.diff_amount ? `¥${recon.diff_amount}` : '—'}</Field>
          <Field label="置信度">{recon.confidence?.toFixed(2) ?? '—'}</Field>
          <Field label="业务键">{recon.biz_keys.join(', ')}</Field>
          <Field label="分录键">{recon.entry_ids.join(', ')}</Field>
          <Field label="复核人">{recon.reviewed_by ?? '尚未复核'}</Field>

          {canAct && (
            <div className="border-t pt-4">
              <h3 className="font-semibold mb-3">操作</h3>
              <ReconActions reconId={recon.recon_id}
                            diffAmount={recon.diff_amount}
                            onClose={onClose} />
            </div>
          )}
        </div>
      </SheetContent>
    </Sheet>
  )
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex justify-between items-center">
      <span className="text-sm text-muted-foreground">{label}</span>
      <span className="text-sm">{children}</span>
    </div>
  )
}
