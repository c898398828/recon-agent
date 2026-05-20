import { describe, it, expect } from 'vitest'
import { render, screen } from '@testing-library/react'
import { MessageBubble } from '@/components/chat/MessageBubble'

describe('MessageBubble', () => {
  it('text 角色 user:渲染 markdown,带 user 样式', () => {
    const { container } = render(
      <MessageBubble role="user" content="**hi** there" />,
    )
    expect(container.querySelector('strong')?.textContent).toBe('hi')
    expect(container.firstChild).toHaveClass('ml-8')
  })

  it('text 角色 assistant:不带 user 样式', () => {
    const { container } = render(
      <MessageBubble role="assistant" content="reply" />,
    )
    expect(container.firstChild).toHaveClass('mr-8')
    expect(container.firstChild).not.toHaveClass('ml-8')
  })

  it('tool_call:蓝底,展示 tool 名 + JSON 参数', () => {
    const { container } = render(
      <MessageBubble role="assistant" content=""
        toolCall={{ name: 'batch_confirm', input: { max: 10 } }} />,
    )
    expect(screen.getByText(/batch_confirm/)).toBeInTheDocument()
    expect(container.querySelector('pre')?.textContent).toContain('"max": 10')
    expect(container.firstChild).toHaveClass('bg-blue-50')
  })

  it('tool_result 成功:绿底 + JSON 序列化', () => {
    const { container } = render(
      <MessageBubble role="assistant" content=""
        toolResult={{ content: { ok: true, count: 6 } }} />,
    )
    expect(container.firstChild).toHaveClass('bg-green-50')
    expect(container.querySelector('pre')?.textContent).toContain('"count": 6')
  })

  it('tool_result 错误:红底 + error 文本', () => {
    const { container } = render(
      <MessageBubble role="assistant" content=""
        toolResult={{ error: 'user_denied' }} />,
    )
    expect(container.firstChild).toHaveClass('bg-red-50')
    expect(screen.getByText(/user_denied/)).toBeInTheDocument()
  })

  it('tool_result 字符串 content 直接输出不 JSON.stringify', () => {
    const { container } = render(
      <MessageBubble role="assistant" content=""
        toolResult={{ content: 'plain text result' }} />,
    )
    expect(container.querySelector('pre')?.textContent).toBe('plain text result')
  })

  it('toolCall 优先级高于 text content', () => {
    render(
      <MessageBubble role="assistant" content="ignored"
        toolCall={{ name: 'x', input: {} }} />,
    )
    expect(screen.queryByText('ignored')).not.toBeInTheDocument()
  })
})
