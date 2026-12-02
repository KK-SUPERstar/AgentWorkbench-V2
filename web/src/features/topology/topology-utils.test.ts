import { describe, expect, it } from 'vitest'
import type { Collaboration, Session } from '../../api/types'
import {
  buildTopologyEdges,
  circleLayout,
  decodeLayout,
  directionArrow,
  encodeLayout,
  sessionModelName,
  type Layout,
} from './topology-utils'

const collab = (id: string, extra: Partial<Collaboration> = {}): Collaboration => ({
  id,
  ...extra,
})

describe('topology layout persistence', () => {
  it('round-trips positions and ignores corrupt payloads', () => {
    const positions: Layout = { a: { x: 10, y: 20 }, b: { x: -5, y: 0 } }
    const raw = encodeLayout(positions)
    expect(decodeLayout(raw, ['a', 'b'])).toEqual(positions)
    expect(decodeLayout('{oops', ['a', 'b'])).toEqual({
      a: { x: 120, y: 100 },
      b: { x: 380, y: 100 },
    })
    expect(decodeLayout(raw, ['a', 'b', 'c']).c).toEqual({ x: 640, y: 100 })
    expect(decodeLayout(null, ['a']).a).toEqual({ x: 120, y: 100 })
  })

  it('places every session on a reproducible circle', () => {
    const layout = circleLayout(['s1', 's2', 's3'])
    expect(Object.keys(layout)).toHaveLength(3)
    const [a, b] = [layout.s1, layout.s2]
    // 3 nodes → radius 240; first node sits directly above the center.
    expect(a.x).toBeCloseTo(1100 - 95)
    expect(a.y).toBeCloseTo(750 - 240 - 38)
    // Second node is rotated, so it must move horizontally.
    expect(b.x).not.toBeCloseTo(a.x)
    expect(circleLayout([])).toEqual({})
  })
})

describe('topology edge building', () => {
  it('prefers explicit graph rows and marks the selected collaboration', () => {
    const edges = buildTopologyEdges(
      [collab('c1', { initiator_session_id: 'a', partner_session_id: 'b' })],
      { c1: [{ source: 'a', target: 'c' }] },
      'c1',
    )
    expect(edges).toHaveLength(1)
    expect(edges[0]).toMatchObject({ source: 'a', target: 'c', collaborationId: 'c1', selected: true })
  })

  it('falls back to the initiator pair and mirrors two-way collabs', () => {
    const oneWay = buildTopologyEdges(
      [collab('c1', { initiator_session_id: 'a', partner_session_id: 'b', direction: 'one_way' })],
      {},
    )
    expect(oneWay.map((e) => `${e.source}->${e.target}`)).toEqual(['a->b'])

    const twoWay = buildTopologyEdges(
      [collab('c2', { initiator_session_id: 'a', partner_session_id: 'b', direction: 'two_way' })],
      {},
    )
    expect(twoWay.map((e) => `${e.source}->${e.target}`)).toEqual(['a->b', 'b->a'])
  })

  it('skips collabs without usable endpoints or rows', () => {
    expect(
      buildTopologyEdges(
        [
          collab('c1', { initiator_session_id: 'a', partner_session_id: 'a' }),
          collab('c2'),
          collab('c3', { initiator_session_id: 'a', partner_session_id: 'b' }),
        ],
        { c3: [{ source: '', target: 'b' }] },
      ),
    ).toEqual([])
  })
})

describe('node labels', () => {
  it('prefers the model snapshot display name over the adapter', () => {
    const session = { adapter_type: 'pydantic_ai' } as Session
    expect(sessionModelName(session)).toBe('pydantic_ai')
    expect(sessionModelName({ ...session, model_snapshot: { display_name: 'GPT' } })).toBe('GPT')
  })

  it('renders direction arrows', () => {
    expect(directionArrow('two_way')).toBe('↔')
    expect(directionArrow('one_way')).toBe('→')
    expect(directionArrow(null)).toBe('→')
  })
})
