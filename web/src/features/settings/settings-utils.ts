export const RUNTIME_KEY_LABELS: Record<string, string> = {
  project_id: 'settings.runtime.projectId',
  max_concurrent_inference: 'settings.runtime.maxConcurrent',
  memory_auto_record: 'settings.runtime.memoryAutoRecord',
  ui_scale: 'settings.runtime.uiScale',
  sidebar_width: 'settings.runtime.sidebarWidth',
  inspector_width: 'settings.runtime.inspectorWidth',
  web_home_mode: 'settings.runtime.webHomeMode',
  codex_home_mode: 'settings.runtime.codexHomeMode',
}

export function runtimeKeyLabel(key: string): string {
  return RUNTIME_KEY_LABELS[key] ?? key
}

export function formatJson(value: unknown): string {
  try {
    return JSON.stringify(value, null, 2)
  } catch {
    return String(value)
  }
}

export function parseJsonLoose(text: string): unknown {
  const trimmed = text.trim()
  if (!trimmed) return null
  try {
    return JSON.parse(trimmed)
  } catch {
    // Single-word scalars are common manual edits (true/false/numbers).
    if (/^-?\d+(\.\d+)?$/.test(trimmed)) return Number(trimmed)
    if (trimmed === 'true') return true
    if (trimmed === 'false') return false
    return trimmed
  }
}
