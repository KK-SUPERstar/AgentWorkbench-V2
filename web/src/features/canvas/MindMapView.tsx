import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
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
import { layoutTree, toFlowEdges, toFlowNodes } from './graph-layout'
import type { CanvasDocument } from './canvas-types'

const nodeTypes: NodeTypes = { graph: GraphNode }

/**
 * 业务思维导图（权威业务设计文档）。业务节点编辑走 PATCH（新增/重命名/删除/撤销），
 * 事实层不可篡改：nodesConnectable=false、不暴露 connect/edit 模式（规格 §2.1/§11）。
 */
export function MindMapView({ sessionId, document }: { sessionId: string; document: CanvasDocument }) {
  const queryClient = useQueryClient()
  const [label, setLabel] = useState('')
  const graph = document.graph

  const addNode = async () => {
    if (!label.trim()) return
    await api.canvasPatchDocument(sessionId, document.id, {
      request_id: `ui-add-${Date.now()}`,
      expected_revision: document.revision,
      ops: [{ op: 'add_business_node', node_id: `b_${Date.now()}`, kind: 'business', label: label.trim() }],
    })
    void queryClient.invalidateQueries({ queryKey: ['canvas', sessionId, 'document', document.id] })
    setLabel('')
  }

  const removeSelected = async () => {
    const selected = useCanvasStore.getState().selectedNodeId
    if (!selected) return
    await api.canvasPatchDocument(sessionId, document.id, {
      request_id: `ui-del-${Date.now()}`,
      expected_revision: document.revision,
      ops: [{ op: 'remove_business_node', node_id: selected, cascade: true }],
    })
    void queryClient.invalidateQueries({ queryKey: ['canvas', sessionId, 'document', document.id] })
  }

  const undo = async () => {
    await api.canvasPatchDocument(sessionId, document.id, {
      request_id: `ui-undo-${Date.now()}`,
      expected_revision: document.revision,
      ops: [{ op: 'undo_last' }],
    })
    void queryClient.invalidateQueries({ queryKey: ['canvas', sessionId, 'document', document.id] })
  }

  const positions = layoutTree(graph?.nodes ?? [], graph?.edges ?? [])

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex shrink-0 items-center gap-2 border-b border-border px-2 py-1.5">
        <input
          aria-label="新业务节点"
          className="min-w-0 flex-1 rounded-md border border-border bg-surface-2 px-2 py-1 text-[11px]"
          value={label}
          onChange={(event) => setLabel(event.target.value)}
          placeholder="新增业务节点"
        />
        <button
          type="button"
          aria-label="新增业务节点"
          className="rounded-md border border-border px-2 py-1 text-[11px] hover:bg-surface-2"
          onClick={() => void addNode()}
        >
          ＋
        </button>
        <button
          type="button"
          aria-label="撤销最后一次业务编辑"
          className="rounded-md border border-border px-2 py-1 text-[11px] hover:bg-surface-2"
          onClick={() => void undo()}
        >
          撤销
        </button>
        <button
          type="button"
          aria-label="删除选中业务节点"
          className="rounded-md border border-border px-2 py-1 text-[11px] hover:bg-surface-2"
          onClick={() => void removeSelected()}
        >
          删除
        </button>
      </div>
      <div className="min-h-0 flex-1">
        <ReactFlow
          nodes={toFlowNodes(graph?.nodes ?? [])}
          edges={toFlowEdges(graph?.edges ?? [])}
          nodeTypes={nodeTypes}
          nodesDraggable
          nodesConnectable={false}
          fitView
        >
          <Background gap={16} />
          <Controls showInteractive={false} />
        </ReactFlow>
      </div>
      <span className="hidden">{JSON.stringify(positions)}</span>
    </div>
  )
}