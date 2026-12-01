import { Send, Square } from 'lucide-react'
import { useRef, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { ApiError } from '../../api/client'
import { api } from '../../api/endpoints'
import { useT } from '../../lib/i18n'
import { useAppStore } from '../../stores/app'
import { Button } from '../../components/ui/button'
import { Textarea } from '../../components/ui/input'

export function Composer({ sessionId, running }: { sessionId: string; running: boolean }) {
  const t = useT()
  const queryClient = useQueryClient()
  const pushToast = useAppStore((state) => state.pushToast)
  const workspaceRequired = useAppStore((state) => state.workspacePrompt?.sessionId === sessionId)
  const [text, setText] = useState('')
  const [sending, setSending] = useState(false)
  const areaRef = useRef<HTMLTextAreaElement>(null)

  const send = async () => {
    const content = text.trim()
    if (!content || sending) return
    setSending(true)
    try {
      try {
        await api.sendConversationMessage(`direct:${sessionId}`, { content })
      } catch (error) {
        // Older backends only expose the legacy session message route.
        if (
          error instanceof ApiError &&
          (error.status === 404 || error.status === 405 || error.status === 501)
        ) {
          await api.sendMessage(sessionId, content)
        } else {
          throw error
        }
      }
      setText('')
      await queryClient.invalidateQueries({ queryKey: ['messages', `direct:${sessionId}`] })
      await queryClient.invalidateQueries({ queryKey: ['context', sessionId] })
      await queryClient.invalidateQueries({ queryKey: ['sessions'] })
    } catch (error) {
      pushToast({
        kind: 'error',
        title: t('toast.failed'),
        detail: error instanceof Error ? error.message : String(error),
      })
    } finally {
      setSending(false)
      areaRef.current?.focus()
    }
  }

  const stop = async () => {
    try {
      await api.stopSession(sessionId)
      pushToast({ kind: 'info', title: t('toast.stopped') })
    } catch (error) {
      pushToast({ kind: 'error', title: t('toast.failed'), detail: `${error}` })
    }
  }

  return (
    <div className="shrink-0 border-t border-border bg-[var(--canvas)] px-4 py-3">
      <div className="mx-auto max-w-[880px]">
        <div className="rounded-xl border border-border bg-surface-1 p-2 shadow-[var(--shadow-1)] focus-within:border-[var(--border-focus)]/60">
          <Textarea
            ref={areaRef}
            value={text}
            rows={2}
            placeholder={workspaceRequired ? t('composer.hint.workspace') : t('composer.placeholder')}
            onChange={(event) => setText(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
                event.preventDefault()
                void send()
              }
            }}
            className="max-h-[168px] min-h-[44px] resize-none border-0 bg-transparent px-1.5 py-1 focus:ring-0"
            disabled={sending}
          />
          <div className="flex items-center justify-between gap-2 px-1 pb-0.5 pt-1">
            <div className="min-w-0 truncate text-[10px] text-fg-subtle">
              {running ? t('composer.hint.running') : `${sessionId} · ${t('app.tagline')}`}
            </div>
            <div className="flex items-center gap-1.5">
              {running ? (
                <Button size="sm" variant="outline" onClick={() => void stop()}>
                  <Square className="fill-current" /> {t('composer.stop')}
                </Button>
              ) : null}
              <Button size="sm" onClick={() => void send()} disabled={sending || !text.trim()}>
                <Send /> {t('composer.send')}
              </Button>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
