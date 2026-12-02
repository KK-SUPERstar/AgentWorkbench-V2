import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  Background,
  BackgroundVariant,
  Controls,
  Handle,
  MarkerType,
  MiniMap,
  ReactFlow,
  useReactFlow,
  type Edge,
  type Node,
  type NodeChange,
  type NodeProps,
  type NodeTypes,
  type OnNodesChange,
  Position as FlowPosition,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import type { Session } from '../../api/types'
import { cn } from '../../lib/utils'
import { Badge, toneForStatus } from '../../components/ui/badge'
import { sessionModelName, type Layout, type Position, type TopologyEdge } from './topology-utils'

const nodeTypes: NodeTypes = { agent: AgentNode }

function AgentNode({ data, selected, id }: NodeProps) {
  const session = (data as { session?: Session }).session as Session | undefined
  if (!session) return null
  return (
    <div
      data-session-id={id}
      className={cn(
        'w-[190px] rounded-xl border bg-surface-1 px-2.5 py-2 shadow-[var(--shadow-1)] transition-colors',
        selected
          ? 'border-[var(--accent-border)] ring-1 ring-[var(--accent-border)]'
          : 'border-border hover:border-border-strong',
      )}
    >
      <Handle type="source" position={FlowPosition.Right} className="!size-2.5 !border-0 !bg-accent" />
      <Handle type="target" position={FlowPosition.Left} className="!size-2.5 !border-0 !bg-accent" />
      <div className="flex items-center gap-1.5">
        <span
          className={cn(
            'size-2 shrink-0 rounded-full',
            toneClass(toneForStatus(session.status)),
          )}
        />
        <span className="truncate text-xs font-semibold text-fg">{session.name}</span>
      </div>
      <div className="mt-0.5 truncate text-[10px] text-fg-subtle">
        {sessionModelName(session)}
      </div>
      <div className="mt-1.5 flex items-center gap-1">
        <Badge variant="accent" className="px-1.5 py-0 text-[10px]">
          {session.adapter_type}
        </Badge>
        <Badge variant={toneForStatus(session.status)} className="px-1.5 py-0 text-[10px]">
          {session.status}
        </Badge>
      </div>
    </div>
  )
}

function toneClass(tone: string): string {
  switch (tone) {
    case 'accent':
      return 'bg-accent'
    case 'success':
      return 'bg-success'
    case 'warning':
      return 'bg-warning'
    case 'danger':
      return 'bg-danger'
    default:
      return 'bg-fg-subtle'
  }
}

function toFlowEdges(edges: TopologyEdge[]): Edge[] {
  return edges.map((edge) => {
    const active = edge.status === 'running'
    const selected = edge.selected
    return {
      id: edge.id,
      source: edge.source,
      target: edge.target,
      type: 'smoothstep',
      markerEnd: { type: MarkerType.ArrowClosed, color: selected ? 'var(--accent)' : undefined },
      style: {
        stroke: selected ? 'var(--accent)' : edge.status === 'failed' ? 'var(--danger)' : 'var(--border)',
        strokeWidth: selected ? 2.4 : active ? 1.8 : 1.2,
      },
      className: selected ? 'topology-edge-selected' : undefined,
      animated: active && !selected,
      data: { collaborationId: edge.collaborationId },
    } as Edge
  })
}

export interface TopologyCanvasProps {
  sessions: Session[]
  edges: TopologyEdge[]
  layout: Layout
  selectedSessionId?: string | null
  connectMode: boolean
  onMove: (id: string, position: Position) => void
  onSelectNode: (id: string) => void
  onConnect: (from: string, to: string) => void
}

export function TopologyCanvas({
  sessions,
  edges,
  layout,
  selectedSessionId,
  connectMode,
  onMove,
  onSelectNode,
  onConnect,
}: TopologyCanvasProps) {
  const rf = useReactFlow()
  const [connectSource, setConnectSource] = useState<string | null>(null)

  const nodes: Node[] = useMemo(
    () =>
      sessions.map((session) => ({
        id: session.id,
        type: 'agent',
        position: layout[session.id] ?? { x: 0, y: 0 },
        data: { session },
        selected: session.id === selectedSessionId,
      })),
    [sessions, layout, selectedSessionId],
  )

  const flowEdges = useMemo(() => toFlowEdges(edges), [edges])

  // Fit once when the node set changes (e.g. first load / new session).
  useEffect(() => {
    if (sessions.length > 0) {
      rf.fitView({ padding: 0.25, duration: 300 })
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessions.length])

  const onNodesChange: OnNodesChange<Node> = useCallback(
    (changes) => {
      for (const change of changes as unknown as NodeChange[]) {
        if (change.type === 'position' && change.position) onMove(change.id, change.position)
      }
    },
    [onMove],
  )

  const onNodeClick = useCallback(
    (_: React.MouseEvent, node: Node) => {
      if (!connectMode) {
        onSelectNode(node.id)
        return
      }
      if (connectSource === null) {
        setConnectSource(node.id)
        return
      }
      if (connectSource === node.id) {
        setConnectSource(null)
        return
      }
      onConnect(connectSource, node.id)
      setConnectSource(null)
    },
    [connectMode, connectSource, onConnect, onSelectNode],
  )

  return (
    <div className="relative h-full min-h-0 w-full" data-connect-mode={connectMode ? 'true' : 'false'}>
      <ReactFlow
        nodes={nodes}
        edges={flowEdges}
        nodeTypes={nodeTypes}
        onNodesChange={onNodesChange}
        onNodeClick={onNodeClick}
        onConnect={(connection) => {
          if (connection.source && connection.target) onConnect(connection.source, connection.target)
        }}
        fitView
        fitViewOptions={{ padding: 0.25 }}
        minZoom={0.3}
        maxZoom={2.2}
        proOptions={{ hideAttribution: true }}
        className="topology-flow"
      >
        <Background variant={BackgroundVariant.Dots} gap={20} size={1} color="var(--border)" />
        <Controls className="!border-border !bg-surface-1" showInteractive={false} />
        <MiniMap
          className="!border-border !bg-surface-1"
          nodeColor={(node) => {
            const status = (node.data as { session?: Session } | undefined)?.session?.status
            const tone = toneForStatus(status)
            if (tone === 'accent') return 'var(--accent)'
            if (tone === 'success') return 'var(--success)'
            if (tone === 'warning') return 'var(--warning)'
            if (tone === 'danger') return 'var(--danger)'
            return 'var(--fg-subtle)'
          }}
          pannable
        />
      </ReactFlow>
      {connectMode ? (
        <div className="pointer-events-none absolute bottom-3 left-3 rounded-lg border border-border bg-surface-raised px-3 py-1.5 text-[11px] text-fg-muted shadow-[var(--shadow-1)]">
          {connectSource === null
            ? '点击源节点，再点击目标节点建立有向协作边'
            : '已选源节点，点击目标节点完成连线；或直接从右侧端口拖拽到目标节点'}
        </div>
      ) : null}
    </div>
  )
}
