import { Card } from '@/components/ui/card'
import { cn } from '@/lib/utils'

export function MetricCard({
  label, value, hint, className,
}: { label: string; value: React.ReactNode; hint?: string; className?: string }) {
  return (
    <Card className={cn('p-4', className)}>
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className="text-2xl font-bold mt-1">{value}</div>
      {hint && <div className="text-xs text-muted-foreground mt-1">{hint}</div>}
    </Card>
  )
}
