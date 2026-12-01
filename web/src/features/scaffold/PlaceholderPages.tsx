import {
  BrainCircuit,
  Eye,
  ListChecks,
  Network,
  Settings,
  UsersRound,
  type LucideIcon,
} from 'lucide-react'
import { EmptyState } from '../../components/ui/empty-state'
import { PageHeader } from '../../components/ui/page'

function FeaturePlaceholder({
  icon: Icon,
  title,
  phase,
  detail,
}: {
  icon: LucideIcon
  title: string
  phase: string
  detail: string
}) {
  return (
    <div className="flex h-full flex-col">
      <PageHeader title={title} description={detail} />
      <div className="flex flex-1 items-center justify-center">
        <EmptyState
          icon={<Icon />}
          title={`${title} · ${phase}`}
          hint="该页面在迁移计划中按阶段接入真实 API，当前版本不提供模拟数据。"
        />
      </div>
    </div>
  )
}

export function GroupsPage() {
  return (
    <FeaturePlaceholder
      icon={UsersRound}
      title="群组会话"
      phase="S5"
      detail="多 Agent 群组、接力轮次、验收与人工插话。"
    />
  )
}

export function TopologyPage() {
  return (
    <FeaturePlaceholder
      icon={Network}
      title="执行拓扑"
      phase="S6"
      detail="协作有向图、投递积压与实时拓扑。"
    />
  )
}

export function TasksPage() {
  return (
    <FeaturePlaceholder
      icon={ListChecks}
      title="任务与恢复"
      phase="S7"
      detail="任务预算、轮次用量、不确定投递与核验。"
    />
  )
}

export function SupervisionPage() {
  return (
    <FeaturePlaceholder
      icon={Eye}
      title="监督"
      phase="S8"
      detail="监督器、告警流与摘要。"
    />
  )
}

export function MemoryPage() {
  return (
    <FeaturePlaceholder
      icon={BrainCircuit}
      title="记忆中心"
      phase="S8"
      detail="记忆空间、授权、审计与记忆文件。"
    />
  )
}

export function SettingsPage() {
  return (
    <FeaturePlaceholder
      icon={Settings}
      title="设置"
      phase="S8"
      detail="模型、Agent、账号、Harness 与权限。"
    />
  )
}
