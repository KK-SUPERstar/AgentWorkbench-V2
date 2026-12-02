import { Plus, UsersRound } from 'lucide-react'
import { useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { useGroups } from '../../api/queries'
import type { Group } from '../../api/types'
import { useT } from '../../lib/i18n'
import { cn } from '../../lib/utils'
import { Button } from '../../components/ui/button'
import { EmptyState } from '../../components/ui/empty-state'
import { CreateGroupDialog } from './CreateGroupDialog'
import { GroupDetail } from './GroupDetail'
import { GroupList } from './GroupList'

export function GroupsPage() {
  const t = useT()
  const navigate = useNavigate()
  const { groupId } = useParams<{ groupId?: string }>()
  const groupsQuery = useGroups()
  const [createOpen, setCreateOpen] = useState(false)

  const groups = groupsQuery.data ?? []

  const created = (group: Group) => {
    navigate(`/groups/${group.id}`)
  }

  return (
    <div className="flex h-full min-h-0">
      <aside
        className={cn(
          'flex w-full shrink-0 flex-col border-r border-border lg:w-[328px]',
          groupId ? 'hidden lg:flex' : 'flex',
        )}
        aria-label={t('group.page.title')}
      >
        <div className="shrink-0 border-b border-border px-3 py-3">
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0">
              <h1 className="truncate text-[var(--font-size-md)] font-semibold text-fg">
                {t('group.page.title')}
              </h1>
              <p className="mt-0.5 text-[10px] leading-relaxed text-fg-subtle">{t('group.page.hint')}</p>
            </div>
            <Button size="sm" onClick={() => setCreateOpen(true)}>
              <Plus /> {t('group.new')}
            </Button>
          </div>
        </div>
        <GroupList
          groups={groups}
          selectedId={groupId}
          isLoading={groupsQuery.isLoading}
          error={groupsQuery.error}
          onSelect={(id) => navigate(`/groups/${id}`)}
        />
      </aside>

      <section className={cn('min-w-0 flex-1', groupId ? 'block' : 'hidden lg:block')}>
        {groupId ? (
          <GroupDetail
            key={groupId}
            groupId={groupId}
            onBack={() => navigate('/groups')}
            onDeleted={() => navigate('/groups')}
          />
        ) : (
          <div className="flex h-full items-center justify-center px-6">
            <EmptyState
              icon={<UsersRound />}
              title={t('group.select.title')}
              hint={t('group.select.hint')}
            />
          </div>
        )}
      </section>

      {createOpen ? (
        <CreateGroupDialog
          open
          onOpenChange={(open) => {
            if (!open) setCreateOpen(false)
          }}
          onCreated={created}
        />
      ) : null}
    </div>
  )
}
