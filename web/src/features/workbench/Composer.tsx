import {
  ClipboardPaste,
  FileText,
  FolderOpen,
  History,
  Link2,
  Paperclip,
  Send,
  Square,
  X,
} from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { api } from '../../api/endpoints'
import { useT } from '../../lib/i18n'
import { shortId, truncate } from '../../lib/utils'
import { useAppStore } from '../../stores/app'
import { Button } from '../../components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '../../components/ui/menu'
import { Textarea } from '../../components/ui/input'
import { ComposerReferenceDialog, type ReferenceDialogMode } from './ComposerReferenceDialog'
import { composeMessage, referenceId, type ComposerReference, type ReferenceKind } from './composer-refs'

const MAX_HEIGHT = 168
const MIN_HEIGHT = 44

function ReferenceIcon({ kind }: { kind: ReferenceKind }) {
  if (kind === 'workspace') return <FileText size={12} />
  if (kind === 'session') return <History size={12} />
  if (kind === 'url') return <Link2 size={12} />
  return <ClipboardPaste size={12} />
}

export function Composer({ sessionId, running }: { sessionId: string; running: boolean }) {
  const t = useT()
  const queryClient = useQueryClient()
  const pushToast = useAppStore((state) => state.pushToast)
  const workspaceRequired = useAppStore((state) => state.workspacePrompt?.sessionId === sessionId)
  const session = useAppStore((state) => state.sessions.find((item) => item.id === sessionId))
  const [text, setText] = useState('')
  const [references, setReferences] = useState<ComposerReference[]>([])
  const [picker, setPicker] = useState<ReferenceDialogMode | null>(null)
  const [sending, setSending] = useState(false)
  const [stopping, setStopping] = useState(false)
  const [stopHover, setStopHover] = useState(false)
  const areaRef = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    const element = areaRef.current
    if (!element) return
    element.style.height = 'auto'
    element.style.height = `${Math.min(Math.max(element.scrollHeight, MIN_HEIGHT), MAX_HEIGHT)}px`
  }, [text])

  const addReference = (reference: ComposerReference) => {
    setReferences((current) =>
      current.some((item) => item.id === reference.id) ? current : [...current, reference],
    )
  }

  const addClipboard = async () => {
    try {
      if (!navigator.clipboard?.readText) throw new Error('unavailable')
      const clipboard = (await navigator.clipboard.readText()).trim()
      if (!clipboard) {
        pushToast({ kind: 'info', title: t('composer.clipboard.empty') })
        return
      }
      const value = clipboard.slice(0, 4_000)
      addReference({
        id: referenceId('clipboard', value),
        kind: 'clipboard',
        label: truncate(clipboard.replace(/\s+/g, ' '), 42),
        value,
        detail: t('composer.clipboard.chars', { count: clipboard.length }),
      })
    } catch {
      pushToast({ kind: 'error', title: t('composer.clipboard.denied') })
    }
  }

  const send = async () => {
    const content = text.trim()
    if (!content || sending) return
    setSending(true)
    try {
      const payload = composeMessage(content, references, t)
      // 规格 §12：graph_node 引用走结构化 canvas_refs（最多 10 个），服务端核验后注入。
      const graphRefs = references.filter((item) => item.kind === 'graph_node')
      const canvasRefs = graphRefs.slice(0, 10).map((item) => {
          const [canvas_id, node_id, revision] = (item.id.split(':')[1] ?? '').split('|')
          return {
            canvas_id, node_id,
            canvas_revision: Number(revision) || 1,
            generation_id: (item.detail ?? '') || null,
          }
        })
      await api.sendMessage(sessionId, payload, canvasRefs.length ? canvasRefs : undefined)
      setText('')
      setReferences([])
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
    setStopping(true)
    try {
      await api.stopSession(sessionId)
      pushToast({ kind: 'info', title: t('toast.stopped') })
    } catch (error) {
      pushToast({ kind: 'error', title: t('toast.failed'), detail: `${error}` })
    } finally {
      setStopping(false)
    }
  }

  const stopBtnStyle = stopping || stopHover
    ? { background: '#3F2327', color: '#FECACA', borderColor: '#3F2327' }
    : { background: '#242A33', color: '#F1F5F9', borderColor: '#2A2F38' }

  return (
    <div className="shrink-0 border-t border-border bg-[var(--canvas)] px-4 py-3">
      <div className="mx-auto max-w-[880px]">
        {references.length > 0 ? (
          <div className="mb-2 flex flex-wrap gap-1.5">
            {references.map((reference) => (
              <span
                key={reference.id}
                className="flex max-w-[280px] items-center gap-1.5 rounded-md border border-border bg-surface-2 py-1 pl-2 pr-1 text-[11px] text-fg-muted"
              >
                <span className="shrink-0 text-fg-subtle">
                  <ReferenceIcon kind={reference.kind} />
                </span>
                <span className="min-w-0 truncate" title={reference.value}>
                  {reference.label}
                </span>
                <button
                  type="button"
                  aria-label={`${t('composer.refRemove')} ${reference.label}`}
                  onClick={() =>
                    setReferences((current) => current.filter((item) => item.id !== reference.id))
                  }
                  className="flex size-4 shrink-0 items-center justify-center rounded text-fg-subtle hover:bg-surface-3 hover:text-fg focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[var(--border-focus)]"
                >
                  <X size={10} />
                </button>
              </span>
            ))}
          </div>
        ) : null}

        <div className="rounded-xl border border-border bg-surface-1 p-2 shadow-[var(--shadow-1)] focus-within:border-[var(--border-focus)]/60">
          <Textarea
            ref={areaRef}
            value={text}
            rows={1}
            placeholder={workspaceRequired ? t('composer.hint.workspace') : t('composer.placeholder')}
            aria-label={t('composer.placeholder')}
            onChange={(event) => setText(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
                event.preventDefault()
                void send()
              }
            }}
            style={{ height: MIN_HEIGHT }}
            className="resize-none overflow-y-auto border-0 bg-transparent px-1.5 py-1 text-[var(--font-size-base)] leading-relaxed focus:ring-0"
            disabled={sending}
          />
          <div className="flex items-center justify-between gap-2 px-1 pb-0.5 pt-1.5">
            <div className="flex min-w-0 items-center gap-1">
              {running ? (
                <div
                  role="button"
                  tabIndex={0}
                  onClick={() => void stop()}
                  onMouseEnter={() => setStopHover(true)}
                  onMouseLeave={() => setStopHover(false)}
                  className="flex h-9 shrink-0 cursor-pointer items-center gap-1.5 rounded-[10px] border px-3 text-sm font-semibold text-[#F1F5F9] disabled:cursor-not-allowed"
                  style={stopBtnStyle}
                >
                  <Square className="fill-current" size={14} />
                  {stopping ? t('composer.stopping') : t('composer.stop')}
                </div>
              ) : null}
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button
                    size="icon-xs"
                    variant="ghost"
                    aria-label={t('composer.attach')}
                    title={t('composer.attach')}
                  >
                    <Paperclip />
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent side="top" align="start" className="w-[220px]">
                  <DropdownMenuLabel>{t('composer.attach.menu')}</DropdownMenuLabel>
                  <DropdownMenuItem onSelect={() => setPicker('workspace')}>
                    <FolderOpen /> {t('composer.attach.workspace')}
                  </DropdownMenuItem>
                  <DropdownMenuItem onSelect={() => setPicker('session')}>
                    <History /> {t('composer.attach.session')}
                  </DropdownMenuItem>
                  <DropdownMenuItem onSelect={() => setPicker('url')}>
                    <Link2 /> {t('composer.attach.url')}
                  </DropdownMenuItem>
                  <DropdownMenuSeparator />
                  <DropdownMenuItem onSelect={() => void addClipboard()}>
                    <ClipboardPaste /> {t('composer.attach.clipboard')}
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
              <span className="min-w-0 truncate text-[10px] text-fg-subtle">
                {running ? t('composer.hint.running') : `${shortId(sessionId, 12)} \u00b7 ${t('app.tagline')}`}
              </span>
            </div>
            <div className="flex h-9 shrink-0 items-center min-w-[72px] justify-end gap-2">
              {running ? (
                <div
                  className="flex h-9 items-center gap-1.5 rounded-[10px] border border-[#2A2F38] px-3 text-sm font-semibold text-[#F1F5F9]"
                  style={{ backgroundColor: '#242A33' }}
                >
                  <span className="inline-block size-3.5 animate-spin rounded-full border-2 border-[#86EFAC] border-t-transparent" />
                  {t('composer.running')}
                </div>
              ) : (
                <button
                  type="button"
                  onClick={() => void send()}
                  disabled={sending || !text.trim()}
                  className="flex h-9 items-center gap-1.5 rounded-[10px] border px-4 text-sm font-semibold transition-colors"
                  style={{
                    backgroundColor: text.trim() && !sending ? '#c8f26b' : '#2A2F38',
                    color: text.trim() && !sending ? '#102A1A' : '#C4CBD6',
                    borderColor: text.trim() && !sending ? '#c8f26b' : '#444C59',
                  }}
                >
                  {sending ? (
                    <span className="inline-block size-3.5 animate-spin rounded-full border-2 border-current border-t-transparent" style={{ borderColor: '#86EFAC' }} />
                  ) : (
                    <Send size={14} />
                  )}
                  {sending ? t('composer.sending') : t('composer.send')}
                </button>
              )}
            </div>
          </div>
        </div>
      </div>

      {picker ? (
        <ComposerReferenceDialog
          key={picker}
          mode={picker}
          open
          workspacePath={session?.workspace_path}
          onOpenChange={(open) => {
            if (!open) setPicker(null)
          }}
          onCreate={addReference}
        />
      ) : null}
    </div>
  )
}
