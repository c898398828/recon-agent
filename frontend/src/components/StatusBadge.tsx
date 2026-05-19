import { Badge } from '@/components/ui/badge'

const VARIANTS: Record<string, 'default' | 'secondary' | 'destructive' | 'outline'> = {
  matched: 'secondary',
  diff: 'destructive',
  confirmed: 'default',
  rejected: 'outline',
  pending: 'outline',
  approved: 'default',
  denied: 'destructive',
}

export function StatusBadge({ status }: { status: string }) {
  return <Badge variant={VARIANTS[status] || 'outline'}>{status}</Badge>
}
