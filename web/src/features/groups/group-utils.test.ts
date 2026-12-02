import { describe, expect, it } from 'vitest'
import type { Group, GroupMember, GroupMessage } from '../../api/types'
import {
  canPause,
  canResume,
  canSpeak,
  canStop,
  DEFAULT_GROUP_HANDOFF,
  dividerTone,
  groupStatusTone,
  groupMemberActivities,
  isDivider,
  memberName,
  messageAuthor,
  orderedMembers,
  roundLabel,
  speakerMembers,
  userMember,
  verdictTone,
} from './group-utils'

const member = (sessionId: string, role: string, order: number, name = sessionId): GroupMember => ({
  session_id: sessionId,
  role,
  speak_order: order,
  name,
})

const group = (status: string, members: GroupMember[]): Group => ({
  id: 'g1',
  name: 'Relay',
  status,
  members,
})

const message = (kind: string, content = ''): GroupMessage => ({
  id: `m-${kind}`,
  kind,
  content,
})

describe('group status gating', () => {
  it('defaults new groups to conversational message handoff', () => {
    expect(DEFAULT_GROUP_HANDOFF).toBe('message')
  })

  it('maps statuses to badge tones', () => {
    expect(groupStatusTone('active')).toBe('accent')
    expect(groupStatusTone('paused')).toBe('warning')
    expect(groupStatusTone('ended')).toBe('success')
    expect(groupStatusTone('stopped')).toBe('danger')
    expect(groupStatusTone('archived')).toBe('neutral')
    expect(groupStatusTone(undefined)).toBe('neutral')
    expect(verdictTone('accepted')).toBe('success')
    expect(verdictTone('rejected')).toBe('danger')
    expect(verdictTone(null)).toBe('outline')
  })

  it('only allows speech on active groups and pause/resume symmetrically', () => {
    expect(canSpeak({ status: 'active' } as Group)).toBe(true)
    expect(canSpeak({ status: 'paused' } as Group)).toBe(false)
    expect(canPause({ status: 'active' } as Group)).toBe(true)
    expect(canPause({ status: 'paused' } as Group)).toBe(false)
    expect(canResume({ status: 'paused' } as Group)).toBe(true)
    expect(canResume({ status: 'active' } as Group)).toBe(false)
    expect(canStop({ status: 'paused' } as Group)).toBe(true)
    expect(canStop({ status: 'ended' } as Group)).toBe(false)
  })
})

describe('group member ordering', () => {
  const g = group('active', [
    member('b', 'speaker', 2, 'B'),
    member('u', 'user', 0, 'User'),
    member('a', 'speaker', 1, 'A'),
  ])

  it('sorts by speak_order and separates the user seat from speakers', () => {
    expect(orderedMembers(g).map((m) => m.session_id)).toEqual(['u', 'a', 'b'])
    expect(speakerMembers(g).map((m) => m.name)).toEqual(['A', 'B'])
    expect(userMember(g)?.session_id).toBe('u')
    expect(orderedMembers(null)).toEqual([])
  })

  it('resolves author names with explicit fallbacks', () => {
    const members = orderedMembers(g)
    expect(memberName('a', members)).toBe('A')
    expect(memberName('missing', members, 'fallback')).toBe('fallback')
    expect(memberName(null, members)).toBe('—')
    const userMessage: GroupMessage = { id: '1', content: 'hi', role: 'user', session_id: 'u' }
    expect(messageAuthor(userMessage, members, 'User fallback')).toBe('User')
    const agentMessage: GroupMessage = { id: '2', content: 'ok', role: 'agent', session_id: 'ghost', sender: 'S' }
    expect(messageAuthor(agentMessage, members, 'User')).toBe('S')
  })

  it('orders speaking then waiting members and keeps the rest online', () => {
    const members = [
      { ...member('a', 'speaker', 0, 'A'), status: 'running', connection_state: 'connected' },
      { ...member('b', 'speaker', 1, 'B'), status: 'idle', connection_state: 'connected' },
      { ...member('c', 'speaker', 2, 'C'), status: 'idle', connection_state: 'connected' },
    ]
    const entries = groupMemberActivities(members, 'a', 'b', 'active')
    expect(entries.map((entry) => [entry.member.session_id, entry.activity])).toEqual([
      ['a', 'speaking'],
      ['b', 'waiting'],
      ['c', 'online'],
    ])
  })

  it('shows true offline state and clears speaking states after pause', () => {
    const members = [
      { ...member('a', 'speaker', 0), status: 'running', connection_state: 'connected' },
      { ...member('b', 'speaker', 1), status: 'idle', connection_state: 'disconnected' },
    ]
    const entries = groupMemberActivities(members, 'a', 'b', 'paused')
    expect(entries.map((entry) => [entry.member.session_id, entry.activity])).toEqual([
      ['a', 'online'],
      ['b', 'offline'],
    ])
  })

  it('derives the waiting member when the REST snapshot still points at the live speaker', () => {
    const members = [
      { ...member('a', 'speaker', 0), status: 'running' },
      { ...member('b', 'speaker', 1), status: 'idle' },
      { ...member('c', 'speaker', 2), status: 'idle' },
    ]
    const entries = groupMemberActivities(members, 'a', 'a', 'active')
    expect(entries.map((entry) => [entry.member.session_id, entry.activity])).toEqual([
      ['a', 'speaking'],
      ['b', 'waiting'],
      ['c', 'online'],
    ])
  })
})

describe('group timeline dividers', () => {
  it('treats round/verdict/retry as dividers only', () => {
    expect(isDivider(message('round'))).toBe(true)
    expect(isDivider(message('verdict'))).toBe(true)
    expect(isDivider(message('retry'))).toBe(true)
    expect(isDivider(message('group'))).toBe(false)
  })

  it('tones verdicts from real backend content', () => {
    expect(dividerTone(message('verdict', '验收通过：完成'))).toBe('success')
    expect(dividerTone(message('verdict', '验收驳回：继续'))).toBe('danger')
    expect(dividerTone(message('verdict', 'Verdict accepted: ok'))).toBe('success')
    expect(dividerTone(message('verdict', 'plain'))).toBe('default')
    expect(dividerTone(message('retry'))).toBe('warning')
    expect(dividerTone(message('round'))).toBe('default')
  })

  it('formats rounds with and without a max', () => {
    expect(roundLabel({ round_no: 3, max_rounds: 0 }, 'Round {round}', 'Round {round}/{max}')).toBe('Round 3')
    expect(roundLabel({ round_no: 3, max_rounds: 5 }, 'Round {round}', 'Round {round}/{max}')).toBe('Round 3/5')
  })
})
