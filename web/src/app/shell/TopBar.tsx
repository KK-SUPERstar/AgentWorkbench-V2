import { Command, FolderOpen, Info, PanelRight, Plus, RefreshCw, Square, Terminal } from 'lucide-react'
import { useLocation } from 'react-router-dom'
import { api } from '../../api/endpoints'
import { useSessionContext } from '../../api/queries'
import { useT } from '../../lib/i18n'
import { cn, isRunningStatus } from '../../lib/utils'
import { useAppStore } from '../../stores/app'
import { getSocket } from '../socket'
import { Badge, toneForStatus } from '../../components/ui/badge'
import { Button } from '../../components/ui/button'
import { Tooltip } from '../../components/ui/tooltip'
import { Kbd } from '../../components/ui/page'

const routeTitles: Record<string, string> = {
  '/console': 'nav.workbench',
  '/workbench': 'nav.workbench',
  '/groups': 'nav.groups',
  '/topology': 'nav.topology',
  '/tasks': 'nav.tasks',
  '/supervision': 'nav.supervision',
  '/memory': 'nav.memory',
  '/settings': 'nav.settings',
}

export function TopBar() {
  const t = useT()
  const location = useLocation()
  const sessions = useAppStore((state) => state.sessions)
  const selectedId = useAppStore((state) => state.selectedSessionId)
  const prefs = useAppStore((state) => state.prefs)
  const setPref = useAppStore((state) => state.setPref)
  const openDialog = useAppStore((state) => state.openDialog)
  const pushToast = useAppStore((state) => state.pushToast)
  const connection = useAppStore((state) => state.connection)
  const backendStatus = useAppStore((state) => state.backendStatus)
  const backend = useAppStore((state) => state.backend)
  const session = sessions.find((item) => item.id === selectedId) ?? null
  const contextQuery = useSessionContext(selectedId)
  const onWorkbench = location.pathname.startsWith('/workbench')
  const section = '/' + (location.pathname.split('/')[1] ?? '')
  const pageTitle = routeTitles[section] ? t(routeTitles[section]) : t('nav.workbench')
  const running = isRunningStatus(session?.status)

  const stop = async () => {
    if (!session) return
    try {
      await api.stopSession(session.id)
      pushToast({ kind: 'info', title: t('toast.stopped') })
    } catch (error) {
      pushToast({ kind: 'error', title: t('toast.failed'), detail: `${error}` })
    }
  }

  const reconnect = () => {
    getSocket()?.connect()
  }

  return (
    <header className="relative z-20 flex h-[52px] shrink-0 items-center gap-3 border-b border-border bg-[var(--canvas)]/85 px-4 backdrop-blur">
      <div className="flex min-w-0 flex-1 items-center gap-2">
        {onWorkbench && session ? (
          <>
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <h1 className="max-w-[46ch] truncate text-[var(--font-size-md)] font-semibold tracking-[-0.01em] text-fg">
                  {session.name || t('common.unknown')}
                </h1>
                <Badge variant={toneForStatus(session.status)}>
                  {t(`status.${session.status || 'idle'}`)}
                </Badge>
              </div>
              <div className="mt-0.5 flex items-center gap-2 text-[10px] text-fg-subtle">
                {session.model_snapshot?.display_name ? (
                  <span className="flex items-center gap-1">
                    <Terminal size={10} />
                    {session.model_snapshot.display_name}
                  </span>
                ) : (
                  <span>{t('session.noModel')}</span>
                )}
                {session.workspace_path ? (
                  <button
                    type="button"
                    onClick={() => openDialog('workspace-picker', { sessionId: session.id })}
                    className="flex max-w-[36ch] items-center gap-1 rounded px-1 py-0.5 transition-colors hover:bg-surface-2 hover:text-fg-muted"
                    title={session.workspace_path}
                  >
                    <FolderOpen size={10} />
                    <span className="truncate">{session.workspace_path}</span>
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => openDialog('workspace-picker', { sessionId: session.id })}
                    className="rounded px-1 py-0.5 text-warning transition-colors hover:bg-warning-dim"
                  >
                    {t('session.selectWorkspace')}
                  </button>
                )}
                {contextQuery.data?.pending ? (
                  <span className="text-info">
                    {t('chat.meta.pending')} {contextQuery.data.pending}
                  </span>
                ) : null}
              </div>
            </div>
          </>
        ) : (
          <h1 className="truncate text-[var(--font-size-md)] font-semibold text-fg">{pageTitle}</h1>
        )}
      </div>

      <div className="flex shrink-0 items-center gap-1.5">
        {running ? (
          <Button size="sm" variant="outline" onClick={() => void stop()}>
            <Square className="fill-current" /> {t('composer.stop')}
          </Button>
        ) : null}

        <button
          type="button"
          onClick={reconnect}
          className="hidden items-center gap-1.5 rounded-md border border-border bg-surface-1 px-2 py-1 text-[11px] text-fg-muted transition-colors hover:border-border-strong hover:text-fg sm:flex"
          title={backendStatus === 'offline' ? t('connection.backendOffline') : undefined}
        >
          <span
            className={cn(
              'size-1.5 rounded-full',
              backendStatus === 'offline'
                ? 'bg-danger'
                : connection === 'connected'
                  ? 'bg-success'
                  : connection === 'connecting' || connection === 'reconnecting'
                    ? 'bg-warning'
                    : 'bg-danger',
            )}
          />
          {backendStatus === 'offline'
            ? t('connection.backendOffline')
            : connection === 'connected'
              ? t('connection.connected')
              : connection === 'reconnecting'
                ? t('connection.reconnecting')
                : connection === 'connecting'
                  ? t('connection.connecting')
                  : t('connection.disconnected')}
          {backend.latencyMs != null ? (
            <span className="tabular-nums text-fg-subtle">{backend.latencyMs}ms</span>
          ) : null}
          {connection !== 'connected' ? <RefreshCw size={10} /> : null}
        </button>

        <Tooltip content={t('session.new')}>
          <Button
            size="icon-sm"
            variant="ghost"
            onClick={() => openDialog('new-session')}
            aria-label={t('session.new')}
          >
            <Plus />
          </Button>
        </Tooltip>
        <Tooltip content="命令面板">
          <Button
            size="sm"
            variant="ghost"
            className="gap-1.5 px-2 text-fg-subtle"
            onClick={() => openDialog('command-palette')}
          >
            <Command size={13} />
            <Kbd>Ctrl K</Kbd>
          </Button>
        </Tooltip>
        {onWorkbench && session ? (
          <Tooltip content={t('session.info')}>
            <Button
              size="icon-sm"
              variant="ghost"
              onClick={() => openDialog('session-info', { sessionId: session.id })}
              aria-label={t('session.info')}
            >
              <Info />
            </Button>
          </Tooltip>
        ) : null}
        {onWorkbench ? (
          <Tooltip content={prefs.inspectorVisible ? t('layout.hideInspector') : t('layout.showInspector')}>
            <Button
              size="icon-sm"
              variant={prefs.inspectorVisible ? 'secondary' : 'ghost'}
              onClick={() => setPref('inspectorVisible', !prefs.inspectorVisible)}
              aria-label={t('inspector.title')}
              aria-pressed={prefs.inspectorVisible}
            >
              <PanelRight />
            </Button>
          </Tooltip>
        ) : null}
      </div>
    </header>
  )
}
