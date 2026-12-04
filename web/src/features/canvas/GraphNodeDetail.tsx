import { SourcePreview } from './SourcePreview'
import type { CanvasDocument } from './canvas-types'

export function GraphNodeDetail({
  document,
  nodeId,
  source,
  onClose,
}: {
  document: CanvasDocument
  nodeId: string
  source: { path: string; lines: string[]; generation_id?: string | null } | null
  onClose: () => void
}) {
  const node = document.graph?.nodes.find((n) => n.id === nodeId)
  if (!node) return null
  const ref = node.source_refs?.[0]
  return (
    <div className="border-t border-border bg-surface-2 p-2" data-node-detail>
      <div className="flex items-center justify-between gap-2">
        <div className="min-w-0">
          <div className="truncate text-[11px] font-medium text-fg">{node.label}</div>
          <div className="text-[9px] text-fg-subtle">
            {node.kind} · {node.origin}
            {ref?.relative_path ? ` · ${ref.relative_path}` : ''}
          </div>
        </div>
        <button type="button" aria-label="关闭节点详情" onClick={onClose} className="text-[11px] text-fg-muted">
          ×
        </button>
      </div>
      {node.summary ? <div className="mt-1 text-[10px] text-fg-muted">{node.summary}</div> : null}
      {source ? (
        <SourcePreview path={source.path} lines={source.lines} />
      ) : ref?.relative_path ? (
        <div className="mt-1 text-[9px] text-warning">源码预览不可用（版本或权限）</div>
      ) : null}
    </div>
  )
}