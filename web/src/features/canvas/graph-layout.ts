import type { Edge, Node } from '@xyflow/react'
import type { GraphEdge, GraphNode } from './canvas-types'

/** 上游/服务端节点 → React Flow 节点（稳定 id，主题色由全局 CSS 变量提供）。 */
export function toFlowNodes(nodes: GraphNode[]): Node[] {
  return nodes.map((node) => ({
    id: node.id,
    position: { x: 0, y: 0 },
    data: { label: node.label, kind: node.kind, origin: node.origin },
    type: 'graph',
  }))
}

export function toFlowEdges(edges: GraphEdge[]): Edge[] {
  return edges.map((edge) => ({
    id: edge.id,
    source: edge.source,
    target: edge.target,
    type: 'smoothstep',
    label: edge.kind,
    data: { kind: edge.kind, origin: edge.origin },
  }))
}

/** 确定性目录/树布局：同层横向排布，层深决定纵向（规格 §11）。 */
export function layoutTree(nodes: GraphNode[], edges: GraphEdge[]): Record<string, { x: number; y: number }> {
  const childrenOf = new Map<string, string[]>()
  const parents = new Set<string>()
  for (const edge of edges) {
    if (edge.kind === 'contains' || edge.kind === 'business_child') {
      const list = childrenOf.get(edge.source) ?? []
      list.push(edge.target)
      childrenOf.set(edge.source, list)
      parents.add(edge.target)
    }
  }
  const roots = nodes.filter((n) => !parents.has(n.id) || (childrenOf.size === 0))
  const positions: Record<string, { x: number; y: number }> = {}
  const COLUMN_GAP = 220
  const ROW_GAP = 90

  const assign = (nodeId: string, depth: number, row: { value: number }) => {
    const kids = childrenOf.get(nodeId) ?? []
    kids.forEach((child) => assign(child, depth + 1, row))
    positions[nodeId] = { x: depth * COLUMN_GAP, y: row.value * ROW_GAP }
    row.value += 1
  }

  let cursor = { value: 0 }
  for (const root of roots) assign(root.id, 0, cursor)
  // 孤立节点（无边）按序排在最右列。
  for (const node of nodes) {
    if (!positions[node.id]) {
      positions[node.id] = { x: 999, y: nodes.indexOf(node) * ROW_GAP }
    }
  }
  return positions
}