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

const EMPTY_COLLAPSED: string[] = []

export function CodeGraphView({ sessionId, document }: { sessionId: string; document: CanvasDocument }) {
  const collapsedIds = useCanvasStore((s) => s.collapsedIds[document.id])
  const collapsed = collapsedIds ?? EMPTY_COLLAPSED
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
  // 折叠：隐藏 collapsedIds 中的节点（视图层过滤）
  const visibleNodes = (graph?.nodes ?? []).filter(
    (node) => !collapsed.includes(node.id),
  )
  return (
    <div className="flex h-full min-h-0 flex-col">
      {graph && graph.warnings.length > 0 ? (
        <div className="shrink-0 px-2 py-1 text-[10px] text-warning" role="status">
          {graph.warnings.join('；')}
        </div>
      ) : null}
      <div className="min-h-0 flex-1" data-collapse-count={collapsed.length}>
        <ReactFlow
          nodes={toFlowNodes(visibleNodes)}
          edges={toFlowEdges(graph?.edges ?? [])}
          nodeTypes={nodeTypes}
          nodesDraggable={document.kind === 'mindmap'}
          nodesConnectable={false}
          fitView
          onNodeClick={(_event, node) => setSelected(node?.id ?? null)}
          onNodeDoubleClick={(_event, node) => {
            const id = node?.id ?? ''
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