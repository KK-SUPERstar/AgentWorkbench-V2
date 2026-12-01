import type { QueryClient } from '@tanstack/react-query'
import { WsClient } from '../api/ws'
import { createEventDispatcher } from '../events/dispatcher'
import { useAppStore } from '../stores/app'
import { translate } from '../lib/i18n'

let socket: WsClient | null = null

/**
 * One socket per document. Execution is server-side; dropping this socket
 * (refresh / close / network loss) never stops an agent, group or task.
 */
export function ensureSocket(queryClient: QueryClient): WsClient {
  if (socket) return socket
  const dispatcher = createEventDispatcher({ queryClient })
  socket = new WsClient({
    onEvent: dispatcher.dispatch,
    onState: (state, _attempt, reason) => {
      useAppStore.getState().setConnection(state)
      if (reason === 'unauthorized') {
        const language = useAppStore.getState().prefs.language
        useAppStore.getState().pushToast({
          kind: 'error',
          title: translate(language, 'error.unauthorized'),
          detail: 'Event stream rejected with 4401',
        })
      }
    },
    onResync: (reason) => {
      const store = useAppStore.getState()
      dispatcher.invalidateAll()
      if (reason === 'reconnected') {
        store.pushToast({
          kind: 'info',
          title: '已重新连接',
          detail: '事件流不重放，已重新拉取快照。',
        })
      }
    },
  })
  return socket
}

export function getSocket(): WsClient | null {
  return socket
}
