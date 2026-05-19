import { Badge } from '@/components/ui/badge'

const COLORS: Record<string, string> = {
  AMOUNT: 'bg-red-100 text-red-800',
  TIMING: 'bg-blue-100 text-blue-800',
  CALIBER: 'bg-amber-100 text-amber-800',
  GRANULARITY: 'bg-purple-100 text-purple-800',
  SUBJECT: 'bg-indigo-100 text-indigo-800',
  MISSING: 'bg-gray-100 text-gray-800',
}

export function DiffTypeTag({ type }: { type: string | null }) {
  if (!type) return <Badge variant="outline">—</Badge>
  return <span className={`text-xs px-2 py-1 rounded ${COLORS[type] || 'bg-gray-100'}`}>{type}</span>
}
