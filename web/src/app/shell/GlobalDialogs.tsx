import { useAppStore } from '../../stores/app'
import { CommandPalette } from '../../features/sessions/CommandPalette'
import { NewSessionDialog } from '../../features/sessions/NewSessionDialog'
import { WorkspaceDialog } from '../../features/sessions/WorkspaceDialog'

export function GlobalDialogs() {
  const dialog = useAppStore((state) => state.dialog)
  const closeDialog = useAppStore((state) => state.closeDialog)

  if (!dialog) return null

  switch (dialog.kind) {
    case 'new-session':
      return <NewSessionDialog open onOpenChange={(open) => (open ? undefined : closeDialog())} />
    case 'command-palette':
      return <CommandPalette open onOpenChange={(open) => (open ? undefined : closeDialog())} />
    case 'workspace-picker':
      return (
        <WorkspaceDialog
          open
          sessionId={typeof dialog.payload?.sessionId === 'string' ? dialog.payload.sessionId : undefined}
          onOpenChange={(open) => (open ? undefined : closeDialog())}
        />
      )
    default:
      return null
  }
}
