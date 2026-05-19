type Props = {
  reason: string
  approval_id: string
}

export function PermissionRequestCard({ reason, approval_id }: Props) {
  return (
    <div className="my-2 p-3 bg-amber-50 border border-amber-200 rounded text-sm">
      ⚠ 已转入主管审批,等待 bob 处理<br />
      <span className="text-xs text-muted-foreground">{reason}</span><br />
      <span className="text-xs font-mono">ID: {approval_id.slice(0, 8)}…</span>
    </div>
  )
}
