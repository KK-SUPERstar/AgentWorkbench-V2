import { expect, test } from '@playwright/test'

test.skip(!process.env.AW_WEB_URL, 'requires a real local backend (AW_WEB_URL)')

test('real local shell loads, authenticates and connects its event stream', async ({ page }, testInfo) => {
  const consoleErrors: string[] = []
  const apiFailures: string[] = []
  page.on('console', (message) => {
    if (message.type() === 'error') consoleErrors.push(message.text())
  })
  page.on('response', (response) => {
    const url = new URL(response.url())
    if (response.status() >= 400 && url.pathname !== '/favicon.ico') {
      apiFailures.push(`${response.status()} ${url.pathname}`)
    }
  })

  await page.goto('/')
  await expect(page).toHaveTitle(/AgentWorkbench/)
  await expect(page.getByText('AgentWorkbench', { exact: true }).first()).toBeVisible()

  const bootstrap = await page.evaluate(() => window.__AW_BOOTSTRAP__)
  expect(bootstrap?.token?.length ?? 0).toBeGreaterThan(20)
  expect(bootstrap?.mode).toBe('web')

  await expect(page.getByText(/Connected|已连接/).first()).toBeVisible({ timeout: 20_000 })
  // 套件内共享后端可能已有其他 spec 留下的会话；侧栏标题渲染即证明外壳工作。
  await expect(page.getByText(/Sessions|会话/).first()).toBeVisible()

  await page.screenshot({ path: testInfo.outputPath('s2-shell.png'), fullPage: true })
  expect(apiFailures).toEqual([])
  expect(consoleErrors).toEqual([])
})
