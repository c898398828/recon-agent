import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { cn } from '@/lib/utils'

type Props = {
  role: 'user' | 'assistant' | 'system'
  content: string
  // 工具调用片段
  toolCall?: { name: string; input: any }
  toolResult?: { content?: any; error?: string }
}

export function MessageBubble({ role, content, toolCall, toolResult }: Props) {
  if (toolCall) {
    return (
      <div className="my-2 text-xs bg-blue-50 border border-blue-200 p-2 rounded">
        <div className="font-mono text-blue-900">🔧 {toolCall.name}</div>
        <pre className="mt-1 overflow-auto">{JSON.stringify(toolCall.input, null, 2)}</pre>
      </div>
    )
  }
  if (toolResult) {
    if (toolResult.error) {
      return (
        <div className="my-2 text-xs bg-red-50 border border-red-200 p-2 rounded">
          ❌ {toolResult.error}
        </div>
      )
    }
    return (
      <div className="my-2 text-xs bg-green-50 border border-green-200 p-2 rounded">
        <div className="font-mono text-green-900">✓ result</div>
        <pre className="mt-1 overflow-auto">
          {typeof toolResult.content === 'string'
            ? toolResult.content
            : JSON.stringify(toolResult.content, null, 2)}
        </pre>
      </div>
    )
  }
  return (
    <div className={cn(
      'my-2 p-3 rounded text-sm',
      role === 'user' ? 'bg-primary/10 ml-8' : 'bg-muted mr-8'
    )}>
      <ReactMarkdown remarkPlugins={[remarkGfm]}>{content}</ReactMarkdown>
    </div>
  )
}
