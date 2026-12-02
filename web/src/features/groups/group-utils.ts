import type { Group, GroupMember, GroupMessage, GroupProgress } from '../../api/types'
import type { Tone } from '../../components/ui/badge'

export const DEFAULT_GROUP_HANDOFF = 'message' as const

export type GroupMemberActivity = 'speaking' | 'waiting' | 'online' | 'offline'

export interface GroupMemberActivityEntry {
  member: GroupMember
  activity: GroupMemberActivity
}

export function groupStatusTone(status?: string | null): Tone {
  switch (status) {
    case 'active':
      return 'accent'
    case 'paused':
      return 'warning'
    case 'ended':
      return 'success'
    case 'stopped':
      return 'danger'
    case 'archived':
      return 'neutral'
    default:
      return 'neutral'
  }
}

export function verdictTone(verdict?: string | null): 'success' | 'danger' | 'outline' {
  if (verdict === 'accepted') return 'success'
  if (verdict === 'rejected') return 'danger'
  return 'outline'
}

export function orderedMembers(group?: Group | null): GroupMember[] {
  return [...(group?.members ?? [])].sort((a, b) => (a.speak_order ?? 0) - (b.speak_order ?? 0))
}

export function speakerMembers(group?: Group | null): GroupMember[] {
  return orderedMembers(group).filter((member) => member.role !== 'user')
}

export function groupMemberActivities(
  members: GroupMember[],
  currentSpeakerId?: string | null,
  nextSpeakerId?: string | null,
  groupStatus?: string | null,
): GroupMemberActivityEntry[] {
  const active = groupStatus === 'active'
  const resolvedCurrent = active
    ? currentSpeakerId ?? members.find((member) => member.status === 'running')?.session_id
    : null
  let resolvedNext = active && nextSpeakerId !== resolvedCurrent ? nextSpeakerId : null
  if (active && resolvedCurrent && !resolvedNext) {
    const speakers = members.filter((member) => member.role !== 'user')
    const currentIndex = speakers.findIndex((member) => member.session_id === resolvedCurrent)
    if (currentIndex >= 0 && speakers.length > 1) {
      resolvedNext = speakers[(currentIndex + 1) % speakers.length]?.session_id ?? null
    }
  }

  const entries = members.map((member) => {
    let activity: GroupMemberActivity = 'online'
    if (member.session_id === resolvedCurrent) {
      activity = 'speaking'
    } else if (member.session_id === resolvedNext) {
      activity = 'waiting'
    } else if (
      member.status === 'deleted' ||
      member.status === 'offline' ||
      member.connection_state === 'disconnected' ||
      member.connection_state === 'offline'
    ) {
      activity = 'offline'
    }
    return { member, activity }
  })

  const priority: Record<GroupMemberActivity, number> = {
    speaking: 0,
    waiting: 1,
    online: 2,
    offline: 3,
  }
  return entries.sort((a, b) => priority[a.activity] - priority[b.activity])
}

export function userMember(group?: Group | null): GroupMember | undefined {
  return orderedMembers(group).find((member) => member.role === 'user')
}

export function progressOf(group?: Group | null): GroupProgress {
  return (group?.progress ?? {}) as GroupProgress
}

export function isTerminalStatus(status?: string | null): boolean {
  return status === 'stopped' || status === 'ended' || status === 'archived'
}

export function canSpeak(group?: Group | null): boolean {
  return group?.status === 'active'
}

export function canPause(group?: Group | null): boolean {
  return group?.status === 'active'
}

export function canResume(group?: Group | null): boolean {
  return group?.status === 'paused'
}

export function canStop(group?: Group | null): boolean {
  return group?.status === 'active' || group?.status === 'paused'
}

export function canEdit(group?: Group | null): boolean {
  return Boolean(group) && group?.status !== 'archived'
}

export function canManageMembers(group?: Group | null): boolean {
  return Boolean(group) && group?.status !== 'archived'
}

export function isDivider(message: GroupMessage): boolean {
  return message.kind === 'round' || message.kind === 'verdict' || message.kind === 'retry'
}

export function dividerTone(message: GroupMessage): 'default' | 'success' | 'danger' | 'warning' {
  if (message.kind === 'verdict') {
    if (/通过|accepted/i.test(message.content)) return 'success'
    if (/驳回|rejected/i.test(message.content)) return 'danger'
    return 'default'
  }
  if (message.kind === 'retry') return 'warning'
  return 'default'
}

export function memberName(
  memberId: string | null | undefined,
  members: GroupMember[],
  fallback?: string | null,
): string {
  if (!memberId) return fallback ?? '—'
  const member = members.find((item) => item.session_id === memberId)
  return member?.name ?? fallback ?? memberId
}

export function messageAuthor(
  message: GroupMessage,
  members: GroupMember[],
  userFallback: string,
): string {
  if (message.role === 'user') {
    return memberName(message.session_id, members, userFallback)
  }
  return memberName(message.session_id, members, message.sender)
}

export function roundLabel(progress: GroupProgress, roundKey: string, maxKey: string): string {
  const round = Number(progress.round_no ?? 0)
  const max = Number(progress.max_rounds ?? 0)
  return max > 0 ? maxKey.replace('{round}', String(round)).replace('{max}', String(max)) : roundKey.replace('{round}', String(round))
}
