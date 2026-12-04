export type CanvasKind = 'structure' | 'dependency' | 'mindmap'
export type NodeKind = 'project' | 'directory' | 'file' | 'class' | 'function' | 'module' | 'business' | 'task'
export type Origin = 'cgc_static' | 'derived' | 'user' | 'agent_proposed'
export type EdgeKind = 'contains' | 'calls' | 'imports' | 'inherits' | 'implements' | 'business_child' | 'business_dependency' | 'binds'

export interface SourceRef {
  generation_id: string
  relative_path: string
  start_line: number | null
  end_line: number | null
  file_hash: string
  qualified_name?: string
}

export interface GraphNode {
  id: string
  kind: NodeKind
  label: string
  origin: Origin
  qualified_name?: string
  summary?: string
  source_refs: SourceRef[]
  has_more?: boolean
  business?: boolean
}

export interface GraphEdge {
  id: string
  source: string
  target: string
  kind: EdgeKind
  origin: Origin
  evidence: SourceRef[]
}

export interface GraphSnapshot {
  generation_id: string | null
  nodes: GraphNode[]
  edges: GraphEdge[]
  truncated: boolean
  next_cursor: string | null
  warnings: string[]
}

export interface CanvasDocument {
  id: string
  conversation_id: string
  workspace_id: string
  kind: CanvasKind
  title: string
  revision: number
  generation_id: string | null
  status: 'loading' | 'ready' | 'stale' | 'failed'
  pending_job_id: string | null
  graph: GraphSnapshot | null
  created_at: string
  updated_at: string
  view?: { view_revision: number; state_json: string } | null
}

export interface CanvasNodeRef {
  canvas_id: string
  node_id: string
  canvas_revision: number
  generation_id: string | null
}