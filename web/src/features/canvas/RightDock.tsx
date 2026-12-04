import { useCallback, useRef } from 'react'
import { useCanvasStore, DEFAULT_WIDTH, type DockTab } from '../../stores/canvas'

/**
 * 右侧唯一容器（规格 §2.2/§11）：检查器与画布共用，可切换页签。
 * 旧 inspectorVisible 语义保留为"默认页签"，画布宽度独立偏好。
 * 窄屏（<900px）时容器占满一行（规格 §2.2 大画布 overlay 由 CSS 处理）。
 * 左边缘分隔条可拖动调整宽度（store 持久化 per-session，280–520px）。
 */
const MIN_W = 280
const MAX_W = 520

export function RightDock({
  sessionId,
  inspector,
  canvas,
}: {
  sessionId: string
  inspector: React.ReactNode
  canvas: React.ReactNode
}) {
  const tab = useCanvasStore((s) => s.tabBySession[sessionId] ?? 'inspector')
  const setTab = useCanvasStore((s) => s.setTab)
  const setCanvasWidth = useCanvasStore((s) => s.setCanvasWidth)
  const storedWidth = useCanvasStore((s) => s.canvasWidthBySession[sessionId])
  const width = storedWidth ?? DEFAULT_WIDTH
  const dragging = useRef<number | null>(null)

  const onPointerDown = useCallback((event: React.PointerEvent) => {
    event.preventDefault()
    dragging.current = event.clientX
    ;(event.target as HTMLElement).setPointerCapture?.(event.pointerId)
  }, [])

  const onPointerMove = useCallback(
    (event: React.PointerEvent) => {
      if (dragging.current == null) return
      const delta = event.clientX - dragging.current
      dragging.current = event.clientX
      setCanvasWidth(sessionId, Math.min(MAX_W, Math.max(MIN_W, width + delta)))
    },
    [sessionId, setCanvasWidth, width],
  )

  const onPointerUp = useCallback(() => {
    dragging.current = null
  }, [])

  return (
    <aside
      className="group relative flex h-full min-w-[280px] shrink-0 flex-col border-l border-border bg-surface"
      data-canvas-dock
      style={{ width: `${width}px`, maxWidth: 'none' }}
    >
      <div
        role="separator"
        aria-label="调整画布宽度"
        aria-orientation="vertical"
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
        className="absolute left-0 top-0 z-10 h-full w-1.5 cursor-col-resize bg-border/60 hover:bg-accent"
      />
      <div className="flex shrink-0 items-center gap-1 border-b border-border px-2 py-1.5" role="tablist">
        {(['inspector', 'canvas'] as DockTab[]).map((item) => (
          <button
            key={item}
            type="button"
            role="tab"
            aria-selected={tab === item}
            aria-label={item === 'inspector' ? '检查器' : '项目画布'}
            className={`rounded-md px-2.5 py-1 text-[11px] font-medium ${
              tab === item ? 'bg-surface-2 text-fg' : 'text-fg-muted hover:text-fg'
            }`}
            onClick={() => setTab(sessionId, item)}
          >
            {item === 'inspector' ? '检查器' : '项目画布'}
          </button>
        ))}
      </div>
      <div className="min-h-0 flex-1">{tab === 'inspector' ? inspector : canvas}</div>
    </aside>
  )
}