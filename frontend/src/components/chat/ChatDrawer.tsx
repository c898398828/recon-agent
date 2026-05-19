import { useEffect, useRef, useState } from 'react'

import {
  Sheet, SheetContent, SheetHeader, SheetTitle,
} from '@/components/ui/sheet'
import { Input } from '@/components/ui/input'
import { Button } from '@/components/ui/button'
import { MessageBubble } from './MessageBubble'
import { PermissionRequestCard } from './PermissionRequestCard'
import { useUiStore } from '@/stores/ui-store'
import { useAuthStore } from '@/stores/auth-store'
import { WsClient } from '@/lib/ws'

type Message =
  | { kind: 'text'; role: 'user' | 'assistant'; content: string }
  | { kind: 'tool_call'; name: string; input: any; id: string }
  | { kind: 'tool_result'; tool_use_id: string; content?: any; error?: string }
  | { kind: 'permission_request'; reason: string; approval_id: string }

export function ChatDrawer() {
  const open = useUiStore((s) => s.chatDrawerOpen)
  const setOpen = useUiStore((s) => s.setChatDrawerOpen)
  const token = useAuthStore((s) => s.token)
  const [msgs, setMsgs] = useState<Message[]>([])
  const [input, setInput] = useState('')
  const [streaming, setStreaming] = useState(false)
  const ws = useRef<WsClient | null>(null)
  const scrollRef = useRef<HTMLDivElement>(null)

  // 连接 ws — drawer 打开时建立, 关闭/卸载时断开
  useEffect(() => {
    if (!open || !token) return
    if (ws.current) return
    ws.current = new WsClient(token)
    ws.current.connect()
    const off = ws.current.on((ev) => {
      if (ev.type === 'assistant_chunk') {
        // 累加到最后一条 assistant 消息
        setMsgs((prev) => {
          const last = prev[prev.length - 1]
          if (last?.kind === 'text' && last.role === 'assistant') {
            return [...prev.slice(0, -1),
                    { ...last, content: last.content + ev.text }]
          }
          return [...prev, { kind: 'text', role: 'assistant', content: ev.text }]
        })
      } else if (ev.type === 'tool_call') {
        setMsgs((prev) => [...prev,
          { kind: 'tool_call', name: ev.tool, input: ev.input, id: ev.id }])
      } else if (ev.type === 'tool_result') {
        setMsgs((prev) => [...prev,
          { kind: 'tool_result', tool_use_id: ev.tool_use_id,
            content: ev.content, error: ev.error }])
      } else if (ev.type === 'permission_request') {
        setMsgs((prev) => [...prev,
          { kind: 'permission_request', reason: ev.reason, approval_id: ev.approval_id }])
      } else if (ev.type === 'turn_end') {
        setStreaming(false)
      }
    })
    return () => {
      off()
      ws.current?.close()
      ws.current = null
    }
  }, [open, token])

  // 自动滚到底
  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' })
  }, [msgs])

  function send() {
    if (!input.trim() || streaming || !ws.current) return
    setMsgs((p) => [...p, { kind: 'text', role: 'user', content: input }])
    ws.current.send({ type: 'user_message', content: input })
    setInput('')
    setStreaming(true)
  }

  return (
    <Sheet open={open} onOpenChange={setOpen}>
      <SheetContent className="sm:max-w-[480px] flex flex-col">
        <SheetHeader>
          <SheetTitle>AI 助手</SheetTitle>
        </SheetHeader>
        <div ref={scrollRef} className="flex-1 overflow-y-auto -mx-6 px-6 my-4">
          {msgs.length === 0 && (
            <div className="text-center text-muted-foreground text-sm py-8">
              问点啥?例如:"最近一次对账批次什么情况"
            </div>
          )}
          {msgs.map((m, i) => {
            if (m.kind === 'text') return <MessageBubble key={i} role={m.role} content={m.content} />
            if (m.kind === 'tool_call') return <MessageBubble key={i} role="assistant" content=""
                toolCall={{ name: m.name, input: m.input }} />
            if (m.kind === 'tool_result') return <MessageBubble key={i} role="assistant" content=""
                toolResult={{ content: m.content, error: m.error }} />
            if (m.kind === 'permission_request') return (
              <PermissionRequestCard key={i} reason={m.reason} approval_id={m.approval_id} />
            )
          })}
        </div>
        <div className="flex gap-2 border-t pt-3">
          <Input value={input} onChange={(e) => setInput(e.target.value)}
                 onKeyDown={(e) => e.key === 'Enter' && send()}
                 placeholder="输入消息..." disabled={streaming} />
          <Button onClick={send} disabled={streaming || !input.trim()}>
            {streaming ? '思考中...' : '发送'}
          </Button>
        </div>
      </SheetContent>
    </Sheet>
  )
}
