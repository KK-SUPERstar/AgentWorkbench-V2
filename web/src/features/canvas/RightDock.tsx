import { useCanvasStore, type DockTab } from '../../stores/canvas'

/**
 * 右侧唯一容器（规格 §2.2/§11）：检查器与画布共用，可切换页签。
 * 旧 inspectorVisible 语义保留为"默认页签"，画布宽度独立偏好。
 * 窄屏（<900px）时容器占满一行（规格 §2.2 大画布 overlay 由 CSS 处理）。
 */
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

  return (
    <aside
      className="flex h-full w-[280px] max-w-[520px] shrink-0 flex-col border-l border-border bg-surface"
      data-canvas-dock
    >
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
      <style>{`
        @media (max-width: 900px) {
          [data-canvas-dock] { width: 100% !important; max-width: none !important; }
        }
      `}</style>
    </aside>
  )
}