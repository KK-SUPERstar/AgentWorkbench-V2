export const PERMISSION_KEYS = ['read', 'write', 'terminal', 'dangerous'] as const

export type PermissionKey = (typeof PERMISSION_KEYS)[number]

export const WORKSPACE_SCOPED_PERMISSIONS: readonly PermissionKey[] = ['write', 'terminal']

export function permissionLabelKey(key: string): string {
  return `permission.${key}`
}

export function permissionHintKey(key: string): string {
  return `permission.${key}.hint`
}

export interface PermissionGrant {
  id: string
  session_id?: string
  permission: string
  granted_by?: string | null
  reason?: string | null
  granted_at?: string | null
  expires_at?: string | null
  revoked_at?: string | null
}
