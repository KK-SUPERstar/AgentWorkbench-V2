import { useEffect, useState } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter } from 'react-router-dom'
import { useAppStore } from '../stores/app'
import { applyAppearance, watchSystemTheme } from '../lib/theme'
import { TooltipProvider } from '../components/ui/tooltip'
import { AppShell } from './shell/AppShell'
import { ensureSocket } from './socket'
import { useBackendConnection } from './connection'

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

  useEffect(() => {
    const socket = ensureSocket(queryClient)
    socket.connect()
    // 页面卸载只关闭客户端 socket；后端是独立服务，Agent 任务不受影响。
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

  // 后端健康看门狗：探测失败只更新 UI 状态，绝不触发 shutdown。
  useBackendConnection(() => {
    ensureSocket(queryClient).connect()
  })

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
