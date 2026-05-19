type WsEvent =
  | { type: 'assistant_chunk'; text: string }
  | { type: 'tool_call'; tool: string; input: any; id: string }
  | { type: 'tool_result'; tool_use_id: string; content?: any; error?: string }
  | { type: 'permission_request'; tool: string; input: any; reason: string; tool_use_id: string; approval_id: string; async_queue: boolean }
  | { type: 'turn_end' }
  | { type: 'error'; message: string }

export class WsClient {
  private socket: WebSocket | null = null
  private listeners = new Set<(ev: WsEvent) => void>()
  private url: string

  constructor(token: string) {
    // dev 走 vite proxy /ws,prod 同源
    const proto = location.protocol === 'https:' ? 'wss:' : 'ws:'
    this.url = `${proto}//${location.host}/ws?token=${encodeURIComponent(token)}`
  }

  connect() {
    if (this.socket?.readyState === WebSocket.OPEN) return
    this.socket = new WebSocket(this.url)
    this.socket.onmessage = (e) => {
      try {
        const ev = JSON.parse(e.data) as WsEvent
        this.listeners.forEach((fn) => fn(ev))
      } catch {}
    }
    this.socket.onclose = () => {
      // 简单重连(指数退避,MVP 不做)
      this.socket = null
    }
  }

  send(msg: any) {
    this.socket?.send(JSON.stringify(msg))
  }

  on(fn: (ev: WsEvent) => void) {
    this.listeners.add(fn)
    return () => { this.listeners.delete(fn) }
  }

  close() {
    this.socket?.close()
    this.socket = null
  }
}

export type { WsEvent }
