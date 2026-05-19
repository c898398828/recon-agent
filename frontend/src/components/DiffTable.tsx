import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from '@/components/ui/table'
import { DiffTypeTag } from '@/components/DiffTypeTag'
import { StatusBadge } from '@/components/StatusBadge'

export type ReconItem = {
  recon_id: string; status: string; diff_type: string | null;
  diff_amount: number | null; confidence: number | null;
  biz_keys: string[]; entry_ids: string[]; reviewed_by: string | null;
}

export function DiffTable({
  items, onRowClick,
}: { items: ReconItem[]; onRowClick: (r: ReconItem) => void }) {
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Recon ID</TableHead>
          <TableHead>状态</TableHead>
          <TableHead>差异类型</TableHead>
          <TableHead>金额</TableHead>
          <TableHead>置信度</TableHead>
          <TableHead>复核人</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {items.map((r) => (
          <TableRow key={r.recon_id} className="cursor-pointer hover:bg-muted/50"
                    onClick={() => onRowClick(r)}>
            <TableCell className="font-mono text-sm">{r.recon_id}</TableCell>
            <TableCell><StatusBadge status={r.status} /></TableCell>
            <TableCell><DiffTypeTag type={r.diff_type} /></TableCell>
            <TableCell>{r.diff_amount ? `¥${r.diff_amount}` : '—'}</TableCell>
            <TableCell>{r.confidence?.toFixed(2) ?? '—'}</TableCell>
            <TableCell className="text-muted-foreground">{r.reviewed_by ?? '—'}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}
