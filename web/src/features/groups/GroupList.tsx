import { Search, UsersRound } from 'lucide-react'
import { useMemo, useState } from 'react'
import type { Group } from '../../api/types'
import { useT } from '../../lib/i18n'
import { cn, formatTime } from '../../lib/utils'
import { Badge } from '../../components/ui/badge'
import { EmptyState } from '../../components/ui/empty-state'
import { LoadingBlock } from '../../components/ui/spinner'
import { Input } from '../../components/ui/input'
import { groupStatusTone, progressOf, verdictTone } from './group-utils'

function statusLabel(t: (key: string) => string, status: string | undefined): string {
  const key = `group.status.${status ?? 'unknown'}`
  const label = t(key)
  return label === key ? (status ?? t('common.unknown')) : label
}

export function GroupList({
  groups,
  selectedId,
  isLoading,
  error,
  onSelect,
}: {
  groups: Group[]
  selectedId?: string | null
  isLoading: boolean
  error: unknown
  onSelect: (groupId: string) => void
}) {
  const t = useT()
  const [search, setSearch] = useState('')

  const filtered = useMemo(() => {
    const needle = search.trim().toLowerCase()
    if (!needle) return groups
    return groups.filter(
      (group) =>
        group.name.toLowerCase().includes(needle) ||
        (group.objective ?? '').toLowerCase().includes(needle) ||
        group.id.toLowerCase().includes(needle),
    )
  }, [groups, search])

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="shrink-0 px-3 pb-2">
        <div className="relative">
          <Search size={13} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-fg-subtle" />
          <Input
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder={t('group.search')}
            aria-label={t('group.search')}
            className="h-8 pl-8 text-[var(--font-size-sm)]"
          />
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto px-2 pb-3">
        {isLoading ? (
          <LoadingBlock label={t('common.loading')} />
        ) : error ? (
          <div className="mx-1 rounded-lg border border-danger/35 bg-danger-dim px-3 py-2 text-[11px] text-fg-muted">
            {error instanceof Error ? error.message : String(error)}
          </div>
        ) : filtered.length === 0 ? (
          <div className="px-2 py-6">
            <EmptyState
              compact
              icon={<UsersRound />}
              title={groups.length === 0 ? t('group.empty.title') : t('group.noMatch')}
              hint={groups.length === 0 ? t('group.empty.hint') : undefined}
            />
          </div>
        ) : (
          <ul className="flex flex-col gap-0.5" aria-label={t('group.page.title')}>
            {filtered.map((group) => {
              const progress = progressOf(group)
              const selected = group.id === selectedId
              return (
                <li key={group.id}>
                  <button
                    type="button"
                    aria-current={selected ? 'true' : undefined}
                    onClick={() => onSelect(group.id)}
                    className={cn(
                      'flex w-full flex-col gap-1 rounded-lg border px-2.5 py-2 text-left transition-colors',
                      selected
                        ? 'border-[var(--accent-border)] bg-surface-3'
                        : 'border-transparent hover:bg-surface-2',
                      group.status === 'archived' && 'opacity-60',
                    )}
                  >
                    <span className="flex w-full items-center gap-1.5">
                      <span className="min-w-0 flex-1 truncate text-[var(--font-size-sm)] font-medium text-fg">
                        {group.name}
                      </span>
                      {progress.verdict === 'accepted' || progress.verdict === 'rejected' ? (
                        <Badge variant={verdictTone(progress.verdict)}>
                          {progress.verdict === 'accepted'
                            ? t('group.verdict.accepted')
                            : t('group.verdict.rejected')}
                        </Badge>
                      ) : null}
                      <Badge variant={groupStatusTone(group.status)}>{statusLabel(t, group.status)}</Badge>
                    </span>
                    <span className="w-full truncate text-[11px] text-fg-muted">
                      {group.objective?.trim() || t('group.objectiveEmpty')}
                    </span>
                    <span className="flex w-full items-center gap-2 text-[10px] text-fg-subtle">
                      <span>{t('group.memberCount', { count: group.members?.length ?? 0 })}</span>
                      <span>·</span>
                      <span>
                        {Number(progress.max_rounds ?? group.max_rounds ?? 0) > 0
                          ? t('group.roundMax', {
                              round: progress.round_no ?? 0,
                              max: progress.max_rounds ?? group.max_rounds ?? 0,
                            })
                          : t('group.round', { round: progress.round_no ?? 0 })}
                      </span>
                      <span>·</span>
                      <span>{group.auto_relay ? t('group.autoRelay') : t('group.manualRelay')}</span>
                      <span className="ml-auto shrink-0">
                        {group.updated_at ? formatTime(group.updated_at) : ''}
                      </span>
                    </span>
                  </button>
                </li>
              )
            })}
          </ul>
        )}
      </div>
    </div>
  )
}
