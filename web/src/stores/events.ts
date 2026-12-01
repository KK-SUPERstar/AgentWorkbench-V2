import { create } from 'zustand'
import type { Json, RuntimeEvent } from '../api/types'
import { uid } from '../lib/utils'

export interface MessageStatusEntry {
  messageId: string
  conversationId?: string | null
  sequence?: number
  status: string
  stage?: string
  error?: string | null
  updatedAt: number
}

export interface LiveNotice {
  id: string
  kind: string
  text: string
  at: number
}

interface EventsState {
  messageStatus: Record<string, MessageStatusEntry>
  notices: Record<string, LiveNotice[]>
  recent: RuntimeEvent[]
  lastSeq: number | null

  pushEvent: (event: RuntimeEvent) => void
  setMessageStatus: (entry: MessageStatusEntry) => void
  addNotice: (scopeId: string, kind: string, text: string) => void
  dismissNotice: (scopeId: string, id: string) => void
  clearNotices: (scopeId: string) => void
}

const MAX_RECENT = 300

export const useEventsStore = create<EventsState>()((set) => ({
  messageStatus: {},
  notices: {},
  recent: [],
  lastSeq: null,

  pushEvent: (event) =>
    set((state) => ({
      recent: [...state.recent, event].slice(-MAX_RECENT),
      lastSeq: typeof event.seq === 'number' ? event.seq : state.lastSeq,
    })),

  setMessageStatus: (entry) =>
    set((state) => ({
      messageStatus: { ...state.messageStatus, [entry.messageId]: entry },
    })),

  addNotice: (scopeId, kind, text) =>
    set((state) => {
      const list = state.notices[scopeId] ?? []
      const next = [...list, { id: uid('notice'), kind, text, at: Date.now() }].slice(-6)
      return { notices: { ...state.notices, [scopeId]: next } }
    }),

  dismissNotice: (scopeId, id) =>
    set((state) => ({
      notices: {
        ...state.notices,
        [scopeId]: (state.notices[scopeId] ?? []).filter((notice) => notice.id !== id),
      },
    })),

  clearNotices: (scopeId) =>
    set((state) => ({ notices: { ...state.notices, [scopeId]: [] } })),
}))

export function messageStatusOf(state: EventsState, messageId: string): MessageStatusEntry | undefined {
  return state.messageStatus[messageId]
}

export function isMessageTerminal(status: string | undefined): boolean {
  return status === 'completed' || status === 'failed' || status === 'cancelled'
}

export function statusFromEvent(data: Json | undefined): string {
  if (!data) return 'unknown'
  const stage = typeof data.status === 'string' ? data.status : undefined
  const deliveryStatus = typeof data.delivery_status === 'string' ? data.delivery_status : undefined
  return stage ?? deliveryStatus ?? 'unknown'
}
