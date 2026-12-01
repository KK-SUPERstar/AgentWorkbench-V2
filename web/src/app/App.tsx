import { useEffect, useState } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter } from 'react-router-dom'
import { api } from '../api/endpoints'
import { useAppStore } from '../stores/app'
import { applyAppearance, watchSystemTheme } from '../lib/theme'
import { TooltipProvider } from '../components/ui/tooltip'
import { AppShell } from './shell/AppShell'
import { ensureSocket } from './socket'

function createQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: 1,
        refetchOnWindowFocus: false,
        staleTime: 2_000,
        gcTime: 5 * 60_000,
      },
    },
  })
}

export default function App() {
  const [queryClient] = useState(createQueryClient)
  const theme = useAppStore((state) => state.prefs.theme)
  const density = useAppStore((state) => state.prefs.density)
  const fontScale = useAppStore((state) => state.prefs.fontScale)
  const monoFontScale = useAppStore((state) => state.prefs.monoFontScale)
  const setBackend = useAppStore((state) => state.setBackend)

  useEffect(() => {
    const socket = ensureSocket(queryClient)
    socket.connect()
    const onBeforeUnload = () => socket.close()
    window.addEventListener('beforeunload', onBeforeUnload)
    return () => window.removeEventListener('beforeunload', onBeforeUnload)
  }, [queryClient])

  useEffect(() => {
    applyAppearance({ theme, density, fontScale, monoFontScale })
    if (theme !== 'system') return undefined
    return watchSystemTheme(() => applyAppearance({ theme, density, fontScale, monoFontScale }))
  }, [theme, density, fontScale, monoFontScale])

  useEffect(() => {
    document.title = 'AgentWorkbench'
  }, [])

  useEffect(() => {
    let alive = true
    const check = async () => {
      const started = performance.now()
      try {
        const info = await api.health()
        if (!alive) return
        setBackend({
          healthy: info.status === 'ready',
          version: info.version,
          latencyMs: Math.round(performance.now() - started),
          checkedAt: Date.now(),
        })
      } catch (error) {
        if (!alive) return
        setBackend({
          healthy: false,
          latencyMs: Math.round(performance.now() - started),
          checkedAt: Date.now(),
          error: error instanceof Error ? error.message : String(error),
        })
      }
    }
    void check()
    const timer = window.setInterval(() => void check(), 10_000)
    return () => {
      alive = false
      window.clearInterval(timer)
    }
  }, [setBackend])

  return (
    <QueryClientProvider client={queryClient}>
      <TooltipProvider delayDuration={300}>
        <BrowserRouter>
          <AppShell />
        </BrowserRouter>
      </TooltipProvider>
    </QueryClientProvider>
  )
}
