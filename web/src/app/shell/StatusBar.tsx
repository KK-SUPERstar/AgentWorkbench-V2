import { useT } from '../../lib/i18n'
import { useAppStore } from '../../stores/app'
import { cn } from '../../lib/utils'

export function StatusBar() {
  const t = useT()
  const connection = useAppStore((state) => state.connection)
  const backend = useAppStore((state) => state.backend)
  const sessions = useAppStore((state) => state.sessions)
  const pushToast = useAppStore((state) => state.pushToast)

  return (
    <footer className="flex h-6 shrink-0 items-center gap-3 border-t border-border bg-surface-1 px-3 text-[10px] text-fg-subtle">
      <span className="flex items-center gap-1.5">
        <span
          className={cn(
            'size-1.5 rounded-full',
            connection === 'connected' && backend.healthy
              ? 'bg-success'
              : connection === 'connecting'
                ? 'bg-warning'
                : 'bg-danger',
          )}
        />
        {connection === 'connected'
          ? backend.healthy
            ? t('connection.connected')
            : t('connection.backendDown')
          : connection === 'connecting'
            ? t('connection.connecting')
            : t('connection.disconnected')}
      </span>
      <span>127.0.0.1</span>
      <span className="tabular-nums">{sessions.length} sessions</span>
      {backend.version ? <span className="ml-auto font-mono">v{backend.version}</span> : null}
      {backend.latencyMs != null ? <span className="tabular-nums">{backend.latencyMs}ms</span> : null}
      <button
        type="button"
        className="rounded px-1 hover:bg-surface-2 hover:text-fg-muted"
        onClick={() =>
          pushToast({
            kind: 'info',
            title: '本地后端',
            detail: backend.healthy ? 'FastAPI 已就绪，Agent 在后台独立运行。' : '等待后端健康检查…',
          })
        }
      >
        local
      </button>
    </footer>
  )
}
