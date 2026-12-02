import { describe, expect, it } from 'vitest'
import type { ComposerReference } from './composer-refs'
import { composeMessage, referenceId } from './composer-refs'
import { translate } from '../../lib/i18n'

const zh = (key: string, vars?: Record<string, string | number>) => translate('zh', key, vars)

function ref(kind: ComposerReference['kind'], label: string, value: string): ComposerReference {
  return { id: referenceId(kind, value), kind, label, value }
}

describe('composeMessage', () => {
  it('leaves plain text untouched without references', () => {
    expect(composeMessage('你好', [], zh)).toBe('你好')
  })

  it('prefixes referenced context before the user text', () => {
    const content = composeMessage(
      '请检查这个文件',
      [
        ref('workspace', 'app.py', 'G:\\AgentWorkbench\\src\\app.py'),
        ref('url', 'docs', 'https://example.com/docs'),
      ],
      zh,
    )
    expect(content).toContain('引用上下文：')
    expect(content).toContain('- 工作区文件：G:\\AgentWorkbench\\src\\app.py')
    expect(content).toContain('- 网页链接：https://example.com/docs')
    expect(content.endsWith('请检查这个文件')).toBe(true)
  })

  it('includes session labels and clipboard payloads', () => {
    const content = composeMessage(
      '继续',
      [
        ref('session', '历史会话', 'sess_123'),
        ref('clipboard', '片段', 'line1\nline2'),
      ],
      zh,
    )
    expect(content).toContain('- 历史会话：历史会话 (sess_123)')
    expect(content).toContain('- 剪贴板内容：\nline1\nline2')
  })
})
