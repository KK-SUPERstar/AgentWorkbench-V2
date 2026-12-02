import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { GroupMember } from '../../api/types'
import { GroupMemberStatusRail } from './GroupMemberStatusRail'

const members: GroupMember[] = [
  { session_id: 'a', role: 'speaker', speak_order: 0, name: 'Alpha', status: 'running' },
  { session_id: 'b', role: 'speaker', speak_order: 1, name: 'Beta', status: 'idle' },
  { session_id: 'c', role: 'speaker', speak_order: 2, name: 'Gamma', status: 'idle' },
]

describe('GroupMemberStatusRail', () => {
  it('renders speaking to waiting handoff and leaves other members online', () => {
    render(
      <GroupMemberStatusRail
        members={members}
        currentSpeakerId="a"
        nextSpeakerId="b"
        groupStatus="active"
      />,
    )

    expect(screen.getByTestId('group-member-status-speaking')).toHaveTextContent('Alpha')
    expect(screen.getByTestId('group-member-status-waiting')).toHaveTextContent('Beta')
    expect(screen.getByTestId('group-member-status-online')).toHaveTextContent('Gamma')
    expect(screen.getByTestId('group-member-handoff-arrow')).toBeInTheDocument()
  })
})
