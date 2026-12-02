import type { Collaboration, CollabEdge, Session } from '../../api/types'

export type Position = { x: number; y: number }

export type Layout = Record<string, Position>

/** Settings value shape: `{"sess_x":{"x":12,"y":34}}`. */
export function encodeLayout(positions: Layout): string {
  return JSON.stringify(
    Object.fromEntries(Object.entries(positions).map(([id, p]) => [id, { x: p.x, y: p.y }])),
  )
}

export function decodeLayout(raw: unknown, sessionIds: string[]): Layout {
  const result: Layout = {}
  if (typeof raw === 'string' && raw.length > 0) {
    try {
      const decoded: unknown = JSON.parse(raw)
      if (decoded && typeof decoded === 'object' && !Array.isArray(decoded)) {
        for (const [id, value] of Object.entries(decoded as Record<string, unknown>)) {
          if (value && typeof value === 'object' && !Array.isArray(value)) {
            const point = value as Record<string, unknown>
            const x = Number(point.x)
            const y = Number(point.y)
            if (Number.isFinite(x) && Number.isFinite(y)) result[id] = { x, y }
          }
        }
      }
    } catch {
      // Corrupt layout falls back to the default grid.
    }
  }
  sessionIds.forEach((id, index) => {
    if (!result[id]) {
      const column = index % 4
      const row = Math.floor(index / 4)
      result[id] = { x: 120 + column * 260, y: 100 + row * 150 }
    }
  })
  return result
}

/** Deterministic circle layout so "auto arrange" is reproducible. */
export function circleLayout(sessionIds: string[]): Layout {
  const count = sessionIds.length
  const radius = Math.max(240, count * 26)
  const center = { x: 1100, y: 750 }
  return Object.fromEntries(
    sessionIds.map((id, index) => {
      const angle = (2 * Math.PI * index) / count - Math.PI / 2
      return [
        id,
        {
          x: center.x + radius * Math.cos(angle) - 95,
          y: center.y + radius * Math.sin(angle) - 38,
        },
      ]
    }),
  )
}

export interface TopologyEdge {
  id: string
  source: string
  target: string
  collaborationId: string
  status?: string
  direction?: string
  mode?: string
  selected: boolean
}

/** Edges come from the collaboration graph; legacy collabs without rows fall
 * back to the initiator→partner pair (and its reverse when two-way). */
export function buildTopologyEdges(
  collaborations: Collaboration[],
  edgesByCollab: Record<string, CollabEdge[]>,
  selectedCollabId?: string | null,
): TopologyEdge[] {
  const edges: TopologyEdge[] = []
  for (const collab of collaborations) {
    const id = collab.id
    if (!id) continue
    const rows = edgesByCollab[id]
    if (rows && rows.length > 0) {
      for (const row of rows) {
        if (!row.source || !row.target) continue
        edges.push({
          id: `${id}:${row.source}:${row.target}`,
          source: row.source,
          target: row.target,
          collaborationId: id,
          status: collab.status,
          direction: collab.direction ?? row.mode ?? 'one_way',
          mode: collab.mode,
          selected: selectedCollabId === id,
        })
      }
    } else {
      const from = collab.initiator_session_id
      const to = collab.partner_session_id
      if (from && to && from !== to) {
        const push = (source: string, target: string) =>
          edges.push({
            id: `${id}:${source}:${target}`,
            source,
            target,
            collaborationId: id,
            status: collab.status,
            direction: collab.direction ?? 'one_way',
            mode: collab.mode,
            selected: selectedCollabId === id,
          })
        push(from, to)
        if (collab.direction === 'two_way') push(to, from)
      }
    }
  }
  return edges
}

export function sessionModelName(session: Session): string {
  return session.model_snapshot?.display_name || session.adapter_type
}

export function directionArrow(direction?: string | null): string {
  return direction === 'two_way' ? '↔' : '→'
}
