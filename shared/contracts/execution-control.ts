// AgentWorkbench Execution Control Plane — TypeScript DTO（前端契约，与后端 OpenAPI 一致）
// 枚举值稳定；时间 ISO-8601；单位明确；可选字段与 nullable 严格区分。
// 后端：api/openapi/execution-control.yaml

export type BudgetStatus = 'healthy' | 'warning' | 'exhausted'
export type ProgressStatus = 'advancing' | 'stalled' | 'blocked' | 'regressing' | 'unknown'
export type PolicyDecision =
  | 'allow' | 'warn' | 'review' | 'approve' | 'partial_approve'
  | 'reject' | 'checkpoint_pause' | 'deny'
export type RecoveryStatus = 'pending' | 'restoring' | 'restored' | 'failed'
export type ControlStatus = 'paused_budget' | 'paused_review' | 'running' | null
export type ExecutionStatus = 'draft' | 'running' | 'paused' | 'completed' | 'cancelled' | string

export interface BudgetDimension {
  unit: 'count' | 'tokens' | 'seconds' | 'ms' | 'slots' | string
  hard_cap: number
  consumed: number
  reserved: number
  available: number
}

export interface TaskBudgetSnapshot {
  task_id: string
  budget_status: BudgetStatus
  policy_version: number
  dimensions: Record<string, BudgetDimension>
  initial_grant: Record<string, number>
  extension_grant: Record<string, number>
  hard_cap: Record<string, number>
}

export interface ExecutionCheckpoint {
  checkpoint_id: string
  task_id: string
  created_at: string
  reason: string
  restorable: boolean
  checksum: string
  policy_version: number
  recovery_status: RecoveryStatus
}

export interface ExecutionControlStatus {
  task_id: string
  execution_status: ExecutionStatus
  control_status: ControlStatus
  pause_reason: string | null
  latest_checkpoint_id: string | null
  supervisor_status: 'available' | 'unavailable'
  resumable: boolean
  checkpoint: ExecutionCheckpoint | null
  updated_at: string
}

export interface ProgressSnapshot {
  task_id: string
  status: ProgressStatus
  reason: string
  evidence: {
    tool_calls: number
    tool_success: number
    test_failures: number
    test_passes: number
    workspace_changed: boolean
  }
}

export interface BudgetRequest {
  id: string
  task_id: string
  requested_budget: Record<string, number>
  approved_budget: Record<string, number>
  decision: 'pending' | 'approve' | 'partial_approve' | 'reject' | 'deny'
  reason: string
  evidence_refs: string[]
  created_at: string
  decided_at: string | null
}

export interface BudgetDecisionEnvelope {
  progress: ProgressSnapshot
  grant: BudgetRequest | null
  decision: {
    decision: PolicyDecision
    reason: string
    evidence_refs: string[]
  }
  reason: string
}

export interface ExecutionEventPayload {
  event_id: string
  sequence: number
  event_type: string
  task_id?: string
  session_id?: string
  agent_id?: string
  turn_id?: string
  timestamp: string
  policy_version?: number
  payload: Record<string, unknown>
}
