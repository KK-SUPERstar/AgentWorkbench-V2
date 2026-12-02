export type ReferenceKind = 'workspace' | 'session' | 'url' | 'clipboard'

export interface ComposerReference {
  id: string
  kind: ReferenceKind
  label: string
  value: string
  detail?: string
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
