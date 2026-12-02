import { describe, expect, it } from 'vitest'
import { resolveLanguage, translate } from './i18n'

describe('i18n', () => {
  it('resolves explicit languages', () => {
    expect(resolveLanguage('zh')).toBe('zh')
    expect(resolveLanguage('en')).toBe('en')
  })

  it('falls back to zh for missing keys', () => {
    expect(translate('en', 'nav.workbench')).toBe('Workbench')
    expect(translate('en', 'missing.key')).toBe('missing.key')
  })

  it('interpolates variables', () => {
    expect(translate('zh', 'chat.meta.pending')).toBe('待处理')
    expect(translate('zh', 'unknown.{name}', { name: 'x' })).toBe('unknown.x')
  })
})
