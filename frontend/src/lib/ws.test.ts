import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { WsClient, type WsEvent } from '@/lib/ws'

class MockWebSocket {
  static instances: MockWebSocket[] = []
  static OPEN = 1
  static CLOSED = 3
  readyState = MockWebSocket.OPEN
  onmessage: ((e: { data: string }) => void) | null = null
  onclose: (() => void) | null = null
  sent: string[] = []
  closed = false
  constructor(public url: string) { MockWebSocket.instances.push(this) }
  send(data: string) { this.sent.push(data) }
  close() { this.closed = true; this.readyState = MockWebSocket.CLOSED; this.onclose?.() }
}

describe('WsClient', () => {
  let originalWS: typeof WebSocket
  beforeEach(() => {
    originalWS = global.WebSocket
    MockWebSocket.instances = []
    ;(global as any).WebSocket = MockWebSocket
    Object.defineProperty(window, 'location', {
      writable: true,
      value: { protocol: 'http:', host: 'localhost:5173' },
    })
  })
  afterEach(() => { (global as any).WebSocket = originalWS })

  it('connect 时把 token 放进 querystring,http → ws', () => {
    const c = new WsClient('abc.def.ghi')
    c.connect()
    const sock = MockWebSocket.instances[0]
    expect(sock.url).toBe('ws://localhost:5173/ws?token=abc.def.ghi')
  })

  it('https 协议升级为 wss', () => {
    Object.defineProperty(window, 'location', {
      writable: true, value: { protocol: 'https:', host: 'example.com' },
    })
    const c = new WsClient('t')
    c.connect()
    expect(MockWebSocket.instances[0].url.startsWith('wss://')).toBe(true)
  })

  it('特殊字符的 token 会被 encodeURIComponent', () => {
    const c = new WsClient('a/b+c=d')
    c.connect()
    expect(MockWebSocket.instances[0].url).toContain('token=a%2Fb%2Bc%3Dd')
  })

  it('on(fn) 注册的 listener 收到解析后的事件', () => {
    const c = new WsClient('t')
    c.connect()
    const received: WsEvent[] = []
    c.on((ev) => received.push(ev))
    const sock = MockWebSocket.instances[0]
    sock.onmessage?.({ data: JSON.stringify({ type: 'turn_end' }) })
    sock.onmessage?.({ data: JSON.stringify({ type: 'assistant_chunk', text: 'hi' }) })
    expect(received).toEqual([
      { type: 'turn_end' },
      { type: 'assistant_chunk', text: 'hi' },
    ])
  })

  it('on 返回的 dispose 能取消订阅', () => {
    const c = new WsClient('t')
    c.connect()
    const received: WsEvent[] = []
    const off = c.on((ev) => received.push(ev))
    off()
    MockWebSocket.instances[0].onmessage?.({ data: '{"type":"turn_end"}' })
    expect(received).toHaveLength(0)
  })

  it('收到非 JSON 不抛错', () => {
    const c = new WsClient('t')
    c.connect()
    expect(() => MockWebSocket.instances[0].onmessage?.({ data: 'not-json' })).not.toThrow()
  })

  it('send 转 JSON', () => {
    const c = new WsClient('t')
    c.connect()
    c.send({ type: 'user_message', content: 'hi' })
    expect(MockWebSocket.instances[0].sent).toEqual([
      JSON.stringify({ type: 'user_message', content: 'hi' }),
    ])
  })

  it('重复 connect 不会建多连接', () => {
    const c = new WsClient('t')
    c.connect()
    c.connect()
    expect(MockWebSocket.instances).toHaveLength(1)
  })

  it('close 调用底层 close', () => {
    const c = new WsClient('t')
    c.connect()
    c.close()
    expect(MockWebSocket.instances[0].closed).toBe(true)
  })
})
