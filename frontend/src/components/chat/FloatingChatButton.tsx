import { MessageSquare } from 'lucide-react'
import { useUiStore } from '@/stores/ui-store'

export function FloatingChatButton() {
  const setOpen = useUiStore((s) => s.setChatDrawerOpen)
  return (
    <button
      onClick={() => setOpen(true)}
      className="fixed bottom-6 right-6 w-14 h-14 rounded-full bg-primary text-primary-foreground shadow-lg flex items-center justify-center hover:scale-105 transition z-10"
      aria-label="打开 AI 对话"
    >
      <MessageSquare className="w-6 h-6" />
    </button>
  )
}
