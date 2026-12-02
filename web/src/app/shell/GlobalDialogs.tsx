import { useAppStore } from '../../stores/app'
import { CommandPalette } from '../../features/sessions/CommandPalette'
import { NewSessionDialog } from '../../features/sessions/NewSessionDialog'
import { PermissionsDialog } from '../../features/sessions/PermissionsDialog'
import { SessionInfoDialog } from '../../features/sessions/SessionInfoDialog'
import { WorkspaceDialog } from '../../features/sessions/WorkspaceDialog'
import { DiagnosticsDialog } from '../../features/system/DiagnosticsDialog'

export function GlobalDialogs() {
  const dialog = useAppStore((state) => state.dialog)
  const closeDialog = useAppStore((state) => state.closeDialog)
  const selectedSessionId = useAppStore((state) => state.selectedSessionId)

  if (!dialog) return null

  const payloadSessionId =
    typeof dialog.payload?.sessionId === 'string' ? dialog.payload.sessionId : null
  const sessionId = payloadSessionId ?? selectedSessionId
  const traceId =
    typeof dialog.payload?.traceId === 'string' ? dialog.payload.traceId : undefined
  const dialogInitial = {
    string: (key: string) => (typeof dialog.payload?.[key] === 'string' ? (dialog.payload[key] as string) : undefined),
  }
  const close = (open: boolean) => {
    if (!open) closeDialog()
  }

  switch (dialog.kind) {
    case 'new-session':
      return (
        <NewSessionDialog
          open
          onOpenChange={close}
          initialAgentId={dialogInitial.string('agentId')}
          initialName={dialogInitial.string('name')}
          initialModelId={dialogInitial.string('modelId')}
          initialWorkspace={dialogInitial.string('workspace')}
        />
      )
    case 'command-palette':
      return <CommandPalette open onOpenChange={close} />
    case 'workspace-picker':
      return <WorkspaceDialog open sessionId={payloadSessionId ?? undefined} onOpenChange={close} />
    case 'session-info':
      return sessionId ? (
        <SessionInfoDialog open sessionId={sessionId} onOpenChange={close} />
      ) : null
    case 'permissions':
      return sessionId ? (
        <PermissionsDialog open sessionId={sessionId} onOpenChange={close} />
      ) : null
    case 'diagnostics':
      return <DiagnosticsDialog open onOpenChange={close} traceId={traceId} />
    default:
      return null
  }
}
