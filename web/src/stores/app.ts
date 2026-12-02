import { create } from 'zustand'
import { persist } from 'zustand/middleware'
import type {
  BackendStatus,
  ConnectionState,
  Group,
  Json,
  LiveTool,
  LiveTurn,
  Session,
  TurnError,
} from '../api/types'
import { uid } from '../lib/utils'

export type SessionFilter = 'all' | 'running' | 'attention'

export interface Prefs {
  theme: 'dark' | 'light' | 'system'
  language: 'zh' | 'en' | 'system'
  density: 'standard' | 'compact' | 'comfortable'
  fontScale: number
  monoFontScale: number
  sidebarWidth: number
  inspectorWidth: number
  inspectorVisible: boolean
}

export type DialogKind =
  | 'new-session'
  | 'command-palette'
  | 'models'
  | 'agents'
  | 'web-accounts'
  | 'codex-accounts'
  | 'session-info'
  | 'diagnostics'
  | 'subscriptions'
  | 'trace-logs'
  | 'system-diagnostics'
  | 'supervisor'
  | 'group-create'
  | 'task-create'
  | 'memory-file'
  | 'budget-recovery'
  | 'workspace-picker'
  | 'permissions'
  | 'shortcuts'

export interface OpenDialog {
  kind: DialogKind
  payload?: Json
}

export interface Toast {
  id: string
  kind: 'info' | 'success' | 'warning' | 'error'
  title: string
  detail?: string
}

export interface BackendState {
  healthy: boolean
  version?: string
  latencyMs?: number
  checkedAt?: number
  error?: string
}

export type ConversationType = 'direct' | 'task' | 'group'

interface AppState {
  sessions: Session[]
  groups: Group[]
  sessionsLoaded: boolean
  selectedSessionId: string | null
  conversationType: ConversationType
  openTabs: string[]
  search: string
  filter: SessionFilter
  selectedGroupId: string | null
  live: Record<string, LiveTurn>
  errors: Record<string, TurnError>
  unread: Record<string, number>
  indexStates: Record<string, Json>
  readAdvice: Record<string, Json[]>
  workspacePrompt: { sessionId: string; at: number } | null
  connection: ConnectionState
  backend: BackendState
  backendStatus: BackendStatus
  prefs: Prefs
  dialog: OpenDialog | null
  toasts: Toast[]

  setSessions: (sessions: Session[]) => void
  setGroups: (groups: Group[]) => void
  selectSession: (id: string | null) => void
  setConversationType: (type: ConversationType) => void
  closeTab: (id: string) => void
  pruneTabs: (validIds: Set<string>) => void
  setSearch: (value: string) => void
  setFilter: (value: SessionFilter) => void
  selectGroup: (id: string | null) => void

  startLive: (sessionId: string, turnId?: string | null) => void
  appendDelta: (sessionId: string, delta: string) => void
  setLiveText: (sessionId: string, text: string) => void
  upsertLiveTool: (sessionId: string, tool: LiveTool) => void
  finishLive: (sessionId: string, status: string) => void
  patchLive: (sessionId: string, patch: Partial<LiveTurn>) => void

  setError: (sessionId: string, error: TurnError | null) => void
  markUnread: (sessionId: string) => void
  clearUnread: (sessionId: string) => void
  setIndexState: (sessionId: string, state: Json) => void
  pushReadAdvice: (sessionId: string, advice: Json) => void
  dismissReadAdvice: (sessionId: string, key: string) => void

  setWorkspacePrompt: (sessionId: string | null) => void
  setConnection: (state: ConnectionState) => void
  setBackend: (state: Partial<BackendState>) => void
  setBackendStatus: (status: BackendStatus) => void
  setPref: <K extends keyof Prefs>(key: K, value: Prefs[K]) => void

  openDialog: (kind: DialogKind, payload?: Json) => void
  closeDialog: () => void
  pushToast: (toast: Omit<Toast, 'id'>) => void
  dismissToast: (id: string) => void
}

const defaultPrefs: Prefs = {
  theme: 'dark',
  language: 'system',
  density: 'standard',
  fontScale: 1,
  monoFontScale: 1,
  sidebarWidth: 288,
  inspectorWidth: 360,
  inspectorVisible: true,
}

const stageByStatus: Record<string, string> = {
  idle: 'idle',
  queued: 'queued',
  running: 'running',
  paused: 'paused',
  completed: 'completed',
  failed: 'failed',
  error: 'failed',
}

export const useAppStore = create<AppState>()(
  persist(
    (set, get) => ({
      sessions: [],
      groups: [],
      sessionsLoaded: false,
      selectedSessionId: null,
      conversationType: 'task' as ConversationType,
      openTabs: [],
      search: '',
      filter: 'all',
      selectedGroupId: null,
      live: {},
      errors: {},
      unread: {},
      indexStates: {},
      readAdvice: {},
      workspacePrompt: null,
      connection: 'disconnected',
      backend: { healthy: false },
      backendStatus: 'starting' as BackendStatus,
      prefs: defaultPrefs,
      dialog: null,
      toasts: [],

      setSessions: (sessions) =>
        set((state) => {
          const selected = state.selectedSessionId
          const stillExists = selected ? sessions.some((s) => s.id === selected) : false
          return {
            sessions,
            sessionsLoaded: true,
            selectedSessionId: stillExists ? selected : selected,
          }
        }),

      setGroups: (groups) => set({ groups }),

      selectSession: (id) =>
        set((state) => {
          if (!id) return { selectedSessionId: null }
          const openTabs = state.openTabs.includes(id)
            ? state.openTabs
            : [...state.openTabs, id].slice(-12)
          return {
            selectedSessionId: id,
            conversationType: 'task' as ConversationType,
            openTabs,
            unread: { ...state.unread, [id]: 0 },
          }
        }),

      closeTab: (id) =>
        set((state) => {
          const openTabs = state.openTabs.filter((tab) => tab !== id)
          let selected = state.selectedSessionId
          if (selected === id) selected = openTabs[openTabs.length - 1] ?? null
          return { openTabs, selectedSessionId: selected }
        }),

      pruneTabs: (validIds) =>
        set((state) => {
          const openTabs = state.openTabs.filter((id) => validIds.has(id))
          const selected =
            state.selectedSessionId && validIds.has(state.selectedSessionId)
              ? state.selectedSessionId
              : (openTabs[openTabs.length - 1] ?? null)
          return { openTabs, selectedSessionId: selected }
        }),

      setSearch: (value) => set({ search: value }),
      setFilter: (value) => set({ filter: value }),
      selectGroup: (id) => set({ selectedGroupId: id }),
      setConversationType: (type) => set({ conversationType: type }),

      startLive: (sessionId, turnId) =>
        set((state) => ({
          live: {
            ...state.live,
            [sessionId]: {
              sessionId,
              turnId: turnId ?? null,
              text: '',
              tools: [],
              running: true,
              status: 'running',
              startedAt: Date.now(),
              lastEvent: 'turn_started',
            },
          },
        })),

      appendDelta: (sessionId, delta) =>
        set((state) => {
          const current = state.live[sessionId] ?? {
            sessionId,
            turnId: null,
            text: '',
            tools: [],
            running: true,
            status: stageByStatus.running,
            startedAt: Date.now(),
          }
          return {
            live: {
              ...state.live,
              [sessionId]: { ...current, text: current.text + delta, lastEvent: 'assistant_delta' },
            },
          }
        }),

      setLiveText: (sessionId, text) =>
        set((state) => {
          const current = state.live[sessionId]
          if (!current) {
            return {
              live: {
                ...state.live,
                [sessionId]: {
                  sessionId,
                  text,
                  tools: [],
                  running: true,
                  status: 'running',
                  startedAt: Date.now(),
                },
              },
            }
          }
          return { live: { ...state.live, [sessionId]: { ...current, text } } }
        }),

      upsertLiveTool: (sessionId, tool) =>
        set((state) => {
          const current = state.live[sessionId] ?? {
            sessionId,
            turnId: null,
            text: '',
            tools: [],
            running: true,
            status: 'running',
            startedAt: Date.now(),
          }
          const existingIndex = current.tools.findIndex((t) => t.callId === tool.callId)
          const tools = [...current.tools]
          if (existingIndex >= 0) {
            tools[existingIndex] = { ...tools[existingIndex], ...tool }
          } else {
            tools.push(tool)
          }
          return {
            live: {
              ...state.live,
              [sessionId]: { ...current, tools, lastEvent: 'tool' },
            },
          }
        }),

      finishLive: (sessionId, status) =>
        set((state) => {
          const current = state.live[sessionId]
          if (!current) return {}
          return {
            live: {
              ...state.live,
              [sessionId]: {
                ...current,
                running: false,
                status,
                lastEvent: status,
              },
            },
          }
        }),

      patchLive: (sessionId, patch) =>
        set((state) => {
          const current = state.live[sessionId]
          if (!current) return {}
          return { live: { ...state.live, [sessionId]: { ...current, ...patch } } }
        }),

      setError: (sessionId, error) =>
        set((state) => {
          const errors = { ...state.errors }
          if (error) errors[sessionId] = error
          else delete errors[sessionId]
          return { errors }
        }),

      markUnread: (sessionId) =>
        set((state) => ({
          unread: { ...state.unread, [sessionId]: (state.unread[sessionId] ?? 0) + 1 },
        })),

      clearUnread: (sessionId) =>
        set((state) => ({ unread: { ...state.unread, [sessionId]: 0 } })),

      setIndexState: (sessionId, state) =>
        set((s) => ({ indexStates: { ...s.indexStates, [sessionId]: state } })),

      pushReadAdvice: (sessionId, advice) =>
        set((state) => {
          const key = adviceKey(advice)
          const list = state.readAdvice[sessionId] ?? []
          if (key && list.some((item) => adviceKey(item) === key)) return {}
          const next = [...list, advice].slice(-20)
          return { readAdvice: { ...state.readAdvice, [sessionId]: next } }
        }),

      dismissReadAdvice: (sessionId, key) =>
        set((state) => {
          const list = (state.readAdvice[sessionId] ?? []).filter((item) => adviceKey(item) !== key)
          return { readAdvice: { ...state.readAdvice, [sessionId]: list } }
        }),

      setWorkspacePrompt: (sessionId) =>
        set({ workspacePrompt: sessionId ? { sessionId, at: Date.now() } : null }),

      setConnection: (state) => set({ connection: state }),
      setBackend: (state) =>
        set((current) => ({ backend: { ...current.backend, ...state } })),
      setBackendStatus: (status) => set({ backendStatus: status }),
      setPref: (key, value) =>
        set((state) => ({ prefs: { ...state.prefs, [key]: value } })),

      openDialog: (kind, payload) => set({ dialog: { kind, payload } }),
      closeDialog: () => set({ dialog: null }),

      pushToast: (toast) => {
        const id = uid('toast')
        set((state) => ({ toasts: [...state.toasts, { ...toast, id }].slice(-4) }))
        setTimeout(() => {
          get().dismissToast(id)
        }, 6000)
      },
      dismissToast: (id) =>
        set((state) => ({ toasts: state.toasts.filter((toast) => toast.id !== id) })),
    }),
    {
      name: 'aw-web-prefs',
      version: 1,
      partialize: (state) => ({
        prefs: state.prefs,
        selectedSessionId: state.selectedSessionId,
        conversationType: state.conversationType,
        openTabs: state.openTabs,
        selectedGroupId: state.selectedGroupId,
      }),
    },
  ),
)

function adviceKey(advice: Json): string {
  const path = String(advice.path ?? '')
  const first = advice.first_line ?? advice.start_line ?? ''
  const last = advice.last_line ?? advice.end_line ?? ''
  const version = advice.version ?? advice.index_version ?? ''
  const turn = advice.turn_id ?? ''
  return `${path}:${first}-${last}:${version}:${turn}`
}

export function selectedSession(state: AppState): Session | null {
  if (!state.selectedSessionId) return null
  return state.sessions.find((s) => s.id === state.selectedSessionId) ?? null
}
