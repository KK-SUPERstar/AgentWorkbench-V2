import { useQuery } from '@tanstack/react-query'
import { useMemo } from 'react'
import {
  ReactFlow,
  Background,
  Controls,
  type NodeTypes,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import { api } from '../../api/endpoints'
import { useCanvasStore } from '../../stores/canvas'
import { GraphNode } from './GraphNode'
import { GraphNodeDetail } from './GraphNodeDetail'
import { layoutTree, toFlowEdges, toFlowNodes } from './graph-layout'
import type { CanvasDocument } from './canvas-types'

const nodeTypes: NodeTypes = { graph: GraphNode }

export function CodeGraphView({ sessionId, document }: { sessionId: string; document: CanvasDocument }) {
  const collapsed = useCanvasStore((s) => s.collapsedIds[document.id] ?? [])
  const setCollapsed = useCanvasStore((s) => s.setCollapsed)
  const selectedNodeId = useCanvasStore((s) => s.selectedNodeId)
  const setSelected = useCanvasStore((s) => s.setSelectedNode)

  const source = useQuery({
    queryKey: ['canvas', sessionId, 'source', document.id, selectedNodeId],
    queryFn: () =>
      selectedNodeId
        ? api.canvasSource(sessionId, document.id, selectedNodeId).catch(() => null)
        : Promise.resolve(null),
    enabled: Boolean(selectedNodeId),
  })

  const positions = useMemo(
    () => layoutTree(document.graph?.nodes ?? [], document.graph?.edges ?? []),
    [document],
  )
  void positions

  const graph = document.graph
  return (
    <div className="flex h-full min-h-0 flex-col">
      {graph && graph.warnings.length > 0 ? (
        <div className="shrink-0 px-2 py-1 text-[10px] text-warning" role="status">
          {graph.warnings.join('；')}
        </div>
      ) : null}
      <div className="min-h-0 flex-1">
        <ReactFlow
          nodes={toFlowNodes(graph?.nodes ?? [])}
          edges={toFlowEdges(graph?.edges ?? [])}
          nodeTypes={nodeTypes}
          nodesDraggable={document.kind === 'mindmap'}
          nodesConnectable={false}
          fitView
          onNodeClick={(event) => setSelected((event as { node?: { id: string } }).node?.id ?? null)}
          onNodeDoubleClick={(event) => {
            const id = (event as { node?: { id: string } }).node?.id ?? ''
            setCollapsed(
              document.id,
              collapsed.includes(id) ? collapsed.filter((x) => x !== id) : [...collapsed, id],
            )
          }}
        >
          <Background gap={16} />
          <Controls showInteractive={false} />
        </ReactFlow>
      </div>
      {selectedNodeId ? (
        <GraphNodeDetail
          document={document}
          nodeId={selectedNodeId}
          source={source.data ?? null}
          onClose={() => setSelected(null)}
        />
      ) : null}
    </div>
  )
}