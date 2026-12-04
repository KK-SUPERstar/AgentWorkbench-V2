export type ReferenceKind = 'workspace' | 'session' | 'url' | 'clipboard' | 'graph_node'

export interface ComposerReference {
  id: string
  kind: ReferenceKind
  label: string
  value: string
  detail?: string
}

/** 画布节点引用（规格 §6.2 CanvasNodeRef）：引用 chip 捕获文档版本。 */
export interface CanvasNodeRef {
  canvas_id: string
  node_id: string
  canvas_revision: number
  generation_id: string | null
}

type Translate = (key: string, vars?: Record<string, string | number>) => string

/**
 * References are real local context, so they travel with the message content
 * instead of pretending to be uploaded attachments.
 */
export function composeMessage(
  text: string,
  references: ComposerReference[],
  t: Translate,
): string {
  if (references.length === 0) return text
  const lines = references.map((reference) =>
    t(`composer.refLine.${reference.kind}`, {
      label: reference.label,
      value: reference.value,
    }),
  )
  return `${t('composer.refsHeader')}\n${lines.join('\n')}\n\n${text}`
}

export function referenceId(kind: ReferenceKind, value: string): string {
  return `${kind}:${value}`
}