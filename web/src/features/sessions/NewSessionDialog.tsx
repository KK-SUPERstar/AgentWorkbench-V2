import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQueryClient } from '@tanstack/react-query'
import { api } from '../../api/endpoints'
import { useAgents, useModels } from '../../api/queries'
import type { Session } from '../../api/types'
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
import { Field, Input } from '../../components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '../../components/ui/select'
import { Switch } from '../../components/ui/switch'

interface NewSessionDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  initialAgentId?: string
  initialName?: string
  initialModelId?: string
  initialWorkspace?: string
}

export function NewSessionDialog({
  open,
  onOpenChange,
  initialAgentId,
  initialName,
  initialModelId,
  initialWorkspace,
}: NewSessionDialogProps) {
  const t = useT()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const pushToast = useAppStore((state) => state.pushToast)
  const selectSession = useAppStore((state) => state.selectSession)
  const models = useModels(true)
  const agents = useAgents(false)
  // The console create-dock prefills agent + goal; the dialog mounts fresh on
  // every open, so lazy initializers consume the payload without effects.
  const [name, setName] = useState(initialName ?? '')
  const [modelId, setModelId] = useState(initialModelId ?? '')
  const [agentId, setAgentId] = useState(initialAgentId ?? '')
  const [workspace, setWorkspace] = useState(initialWorkspace ?? '')
  const [memoryEnabled, setMemoryEnabled] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const modelItems = models.data ?? []
  const agentItems = agents.data ?? []

  const pickAgent = (id: string) => {
    setAgentId(id === 'none' ? '' : id)
    const agent = agentItems.find((item) => item.id === id)
    if (!agent) return
    if (agent.model_config_id && !modelId) setModelId(agent.model_config_id)
    if (agent.default_workspace && !workspace) setWorkspace(agent.default_workspace)
  }

  const create = async () => {
    if (!workspace.trim()) {
      setError(t('dialog.newSession.workspaceRequired'))
      return
    }
    setBusy(true)
    setError(null)
    try {
      const session = (await api.createSession({
        name: name.trim() || '未命名会话',
        model_config_id: modelId || null,
        agent_id: agentId || null,
        workspace_path: workspace.trim() || null,
        memory_enabled: memoryEnabled,
      })) as Session
      await queryClient.invalidateQueries({ queryKey: ['sessions'] })
      selectSession(session.id)
      useAppStore.getState().setConversationType('task')
      pushToast({ kind: 'success', title: t('toast.created'), detail: session.name })
      onOpenChange(false)
      navigate(`/workbench/${session.id}`)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="w-[min(520px,calc(100vw-40px))]">
        <DialogHeader>
          <DialogTitle>{t('dialog.newSession.title')}</DialogTitle>
          <DialogDescription>
            会话只在本地运行；模型密钥保存在后端，不会下发到浏览器。
          </DialogDescription>
        </DialogHeader>
        <DialogBody className="flex flex-col gap-3">
          <Field label={t('dialog.newSession.name')} htmlFor="new-session-name">
            <Input
              id="new-session-name"
              autoFocus
              value={name}
              placeholder="例如：重构会话存储"
              onChange={(event) => setName(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter' && !event.nativeEvent.isComposing) void create()
              }}
            />
          </Field>

          <div className="grid grid-cols-2 gap-3">
            <Field label={t('dialog.newSession.model')} hint={modelItems.length === 0 ? '未配置' : undefined}>
              <Select value={modelId || 'default'} onValueChange={(value) => setModelId(value === 'default' ? '' : value)}>
                <SelectTrigger>
                  <SelectValue placeholder="默认模型" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="default">默认模型</SelectItem>
                  {modelItems.map((model) => (
                    <SelectItem key={model.id} value={model.id}>
                      {model.display_name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Field>
            <Field label={t('dialog.newSession.agent')}>
              <Select value={agentId || 'none'} onValueChange={pickAgent}>
                <SelectTrigger>
                  <SelectValue placeholder="无" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="none">无</SelectItem>
                  {agentItems.map((agent) => (
                    <SelectItem key={agent.id} value={agent.id}>
                      {agent.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Field>
          </div>

          <Field label={t('dialog.newSession.workspace')} required>
            <Input
              value={workspace}
              placeholder="C:\path\to\repo（必填）"
              onChange={(event) => setWorkspace(event.target.value)}
              spellCheck={false}
            />
          </Field>

          <label className="flex items-center justify-between rounded-lg border border-border bg-surface-2 px-3 py-2">
            <div>
              <div className="text-[var(--font-size-sm)] font-medium text-fg">启用记忆</div>
              <div className="text-[11px] text-fg-subtle">默认关闭；开启后该会话可读写自己的记忆空间。</div>
            </div>
            <Switch checked={memoryEnabled} onCheckedChange={setMemoryEnabled} />
          </label>

          {error ? (
            <div className="rounded-md border border-danger/40 bg-danger-dim px-3 py-2 text-[var(--font-size-sm)] text-danger">
              {error}
            </div>
          ) : null}
        </DialogBody>
        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            {t('common.cancel')}
          </Button>
          <Button onClick={() => void create()} disabled={busy}>
            {busy ? t('common.saving') : t('dialog.newSession.create')}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
