import {
  BrainCircuit,
  Eye,
  Info,
  LayoutDashboard,
  ListChecks,
  Network,
  PanelRight,
  Plus,
  ScrollText,
  Search,
  Settings,
  ShieldCheck,
  UsersRound,
} from 'lucide-react'
import { useMemo, useState, type ComponentType } from 'react'
import { useNavigate } from 'react-router-dom'
import { useT } from '../../lib/i18n'
import { cn } from '../../lib/utils'
import { useAppStore } from '../../stores/app'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '../../components/ui/dialog'
import { Input } from '../../components/ui/input'
import { Kbd } from '../../components/ui/page'

interface Command {
  id: string
  label: string
  hint?: string
  icon: ComponentType<{ size?: number | string; className?: string }>
  run: () => void
}

export function CommandPalette({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const t = useT()
  const navigate = useNavigate()
  const sessions = useAppStore((state) => state.sessions)
  const selectedId = useAppStore((state) => state.selectedSessionId)
  const inspectorVisible = useAppStore((state) => state.prefs.inspectorVisible)
  const setPref = useAppStore((state) => state.setPref)
  const selectSession = useAppStore((state) => state.selectSession)
  const openDialog = useAppStore((state) => state.openDialog)
  const closeDialog = useAppStore((state) => state.closeDialog)
  const [query, setQuery] = useState('')
  const [index, setIndex] = useState(0)

  const commands = useMemo<Command[]>(() => {
    const nav: [string, string, ComponentType<{ size?: number | string; className?: string }>][] = [
      ['/workbench', 'nav.workbench', LayoutDashboard],
      ['/groups', 'nav.groups', UsersRound],
      ['/topology', 'nav.topology', Network],
      ['/tasks', 'nav.tasks', ListChecks],
      ['/supervision', 'nav.supervision', Eye],
      ['/memory', 'nav.memory', BrainCircuit],
      ['/settings', 'nav.settings', Settings],
    ]
    const base: Command[] = [
      {
        id: 'new-session',
        label: t('session.new'),
        icon: Plus,
        run: () => {
          closeDialog()
          openDialog('new-session')
        },
      },
      {
        id: 'diagnostics',
        label: t('diagnostics.title'),
        icon: ScrollText,
        run: () => {
          closeDialog()
          openDialog('diagnostics')
        },
      },
      {
        id: 'toggle-inspector',
        label: inspectorVisible ? t('layout.hideInspector') : t('layout.showInspector'),
        icon: PanelRight,
        run: () => {
          closeDialog()
          setPref('inspectorVisible', !inspectorVisible)
        },
      },
      ...(selectedId
        ? ([
            {
              id: 'session-info',
              label: t('session.info'),
              hint: selectedId,
              icon: Info,
              run: () => {
                closeDialog()
                openDialog('session-info', { sessionId: selectedId })
              },
            },
            {
              id: 'session-permissions',
              label: t('session.permissions'),
              hint: selectedId,
              icon: ShieldCheck,
              run: () => {
                closeDialog()
                openDialog('permissions', { sessionId: selectedId })
              },
            },
          ] satisfies Command[])
        : []),
      ...nav.map(([path, key, icon]) => ({
        id: `nav:${path}`,
        label: t(key),
        hint: path,
        icon,
        run: () => {
          closeDialog()
          navigate(path)
        },
      })),
    ]
    const sessionCommands: Command[] = sessions.slice(0, 12).map((session) => ({
      id: `session:${session.id}`,
      label: session.name || session.id,
      hint: session.workspace_path ?? undefined,
      icon: LayoutDashboard,
      run: () => {
        closeDialog()
        selectSession(session.id)
        navigate(`/workbench/${session.id}`)
      },
    }))
    return [...base, ...sessionCommands]
  }, [
    t,
    sessions,
    navigate,
    selectSession,
    openDialog,
    closeDialog,
    selectedId,
    inspectorVisible,
    setPref,
  ])

  const filtered = useMemo(() => {
    const term = query.trim().toLowerCase()
    if (!term) return commands.slice(0, 16)
    return commands
      .filter((command) => `${command.label} ${command.hint ?? ''}`.toLowerCase().includes(term))
      .slice(0, 16)
  }, [commands, query])

  const activeIndex = Math.min(index, Math.max(filtered.length - 1, 0))

  const run = (command: Command | undefined) => {
    if (!command) return
    onOpenChange(false)
    command.run()
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="top-[18%] w-[min(620px,calc(100vw-40px))] translate-y-0" hideClose>
        <DialogHeader className="border-b-0 pb-2">
          <DialogTitle className="sr-only">{t('common.search')}</DialogTitle>
          <DialogDescription className="sr-only">Commands and sessions</DialogDescription>
          <div className="relative">
            <Search size={15} className="absolute left-0 top-1/2 -translate-y-1/2 text-fg-subtle" />
            <Input
              autoFocus
              value={query}
              onChange={(event) => {
                setQuery(event.target.value)
                setIndex(0)
              }}
              onKeyDown={(event) => {
                if (event.key === 'ArrowDown') {
                  event.preventDefault()
                  setIndex((value) => Math.min(value + 1, filtered.length - 1))
                } else if (event.key === 'ArrowUp') {
                  event.preventDefault()
                  setIndex((value) => Math.max(value - 1, 0))
                } else if (event.key === 'Enter') {
                  event.preventDefault()
                  run(filtered[activeIndex])
                }
              }}
              placeholder={t('dialog.commandPalette.placeholder')}
              className="h-10 border-0 bg-transparent pl-7 pr-12 text-[var(--font-size-md)] focus:ring-0"
            />
            <Kbd className="absolute right-0 top-1/2 -translate-y-1/2">Esc</Kbd>
          </div>
        </DialogHeader>
        <div className="max-h-[340px] overflow-y-auto px-2 pb-2">
          {filtered.length === 0 ? (
            <div className="px-3 py-8 text-center text-[var(--font-size-sm)] text-fg-subtle">
              {t('dialog.commandPalette.empty')}
            </div>
          ) : (
            filtered.map((command, commandIndex) => (
              <button
                key={command.id}
                type="button"
                onMouseEnter={() => setIndex(commandIndex)}
                onClick={() => run(command)}
                className={cn(
                  'flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left transition-colors',
                  activeIndex === commandIndex ? 'bg-surface-3 text-fg' : 'text-fg-muted hover:bg-surface-2',
                )}
              >
                <command.icon size={15} className="shrink-0 text-fg-subtle" />
                <span className="min-w-0 flex-1 truncate text-[var(--font-size-sm)]">{command.label}</span>
                {command.hint ? (
                  <span className="max-w-[40%] truncate text-[10px] text-fg-subtle">{command.hint}</span>
                ) : null}
              </button>
            ))
          )}
        </div>
      </DialogContent>
    </Dialog>
  )
}
