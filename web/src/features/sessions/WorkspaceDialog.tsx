import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { api } from '../../api/endpoints'
import { useT } from '../../lib/i18n'
import { useAppStore } from '../../stores/app'
import { Button } from '../../components/ui/button'
import {
  Dialog,
  DialogBody,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '../../components/ui/dialog'
import { Input } from '../../components/ui/input'

export function WorkspaceDialog({
  open,
  sessionId,
  onOpenChange,
}: {
  open: boolean
  sessionId?: string
  onOpenChange: (open: boolean) => void
}) {
  const t = useT()
  const queryClient = useQueryClient()
  const sessions = useAppStore((state) => state.sessions)
  const pushToast = useAppStore((state) => state.pushToast)
  const session = sessions.find((item) => item.id === sessionId) ?? null
  const [path, setPath] = useState(session?.workspace_path ?? '')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const save = async (value: string | null) => {
    if (!sessionId) return
    setBusy(true)
    setError(null)
    try {
      await api.sessionWorkspace(sessionId, value)
      await queryClient.invalidateQueries({ queryKey: ['sessions'] })
      await queryClient.invalidateQueries({ queryKey: ['context', sessionId] })
      await queryClient.invalidateQueries({ queryKey: ['session', sessionId] })
      pushToast({ kind: 'success', title: t('toast.saved') })
      onOpenChange(false)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="w-[min(560px,calc(100vw-40px))]">
        <DialogHeader>
          <DialogTitle>{t('dialog.workspace.title')}</DialogTitle>
          <DialogDescription>
            工作区路径由后端校验并要求已存在。目录浏览器在后续阶段接入，当前可直接粘贴绝对路径。
          </DialogDescription>
        </DialogHeader>
        <DialogBody className="flex flex-col gap-3">
          <Input
            autoFocus
            value={path}
            placeholder="C:\path\to\repo"
            onChange={(event) => setPath(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter' && !event.nativeEvent.isComposing) void save(path.trim())
            }}
            spellCheck={false}
          />
          {session?.workspace_path ? (
            <div className="text-[11px] text-fg-subtle">
              当前：<span className="font-mono text-fg-muted">{session.workspace_path}</span>
            </div>
          ) : null}
          {error ? (
            <div className="rounded-md border border-danger/40 bg-danger-dim px-3 py-2 text-[var(--font-size-sm)] text-danger">
              {error}
            </div>
          ) : null}
        </DialogBody>
        <DialogFooter>
          {session?.workspace_path ? (
            <Button variant="danger-ghost" onClick={() => void save(null)} disabled={busy}>
              清除
            </Button>
          ) : null}
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            {t('common.cancel')}
          </Button>
          <Button onClick={() => void save(path.trim())} disabled={busy || !path.trim()}>
            {busy ? t('common.saving') : t('common.save')}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
