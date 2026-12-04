import { Handle, Position, type NodeProps } from '@xyflow/react'

const KIND_COLOR: Record<string, string> = {
  project: 'var(--accent)',
  directory: '#8b8fa3',
  file: '#6ea8fe',
  class: '#c792ea',
  function: '#7fdb9f',
  business: '#e8b04b',
  task: '#e8b04b',
}

export function GraphNode({ data }: NodeProps) {
  const payload = (data ?? {}) as { label?: string; kind?: string; origin?: string }
  const color = KIND_COLOR[payload.kind ?? ''] ?? '#8b8fa3'
  return (
    <div
      className="rounded-md border border-border bg-surface-2 px-2.5 py-1.5 text-[11px] shadow-sm"
      style={{ borderColor: color }}
      role="button"
      tabIndex={0}
      aria-label={`节点：${payload.label ?? ''}（${payload.kind ?? ''}）`}
    >
      <Handle type="target" position={Position.Left} style={{ background: color }} />
      <div className="font-medium text-fg">{payload.label}</div>
      {payload.origin ? <div className="text-[9px] text-fg-subtle">{payload.origin}</div> : null}
      <Handle type="source" position={Position.Right} style={{ background: color }} />
    </div>
  )
}