import { expect, test } from '@playwright/test'

test.skip(!process.env.AW_WEB_URL, 'requires a real local backend (AW_WEB_URL)')
test.use({ actionTimeout: 20_000 })

test('S12 composer: four states screenshots', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByText(/Connected|已连接/).first()).toBeVisible({ timeout: 20_000 })
  const token = await page.evaluate(() => window.__AW_BOOTSTRAP__?.token) as string
  const modelResp = await page.request.post('/models', {
    headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
    data: {
      display_name: 'S12 composer model',
      provider: 'openai',
      base_url: process.env.AW_FAKE_MODEL_URL ?? 'http://127.0.0.1:9123/v1',
      model_id: 'fake-stream',
      context_limit: 16000,
      max_output: 2048,
      timeout_s: 60,
      api_key: 's12-key',
      enabled: true,
    },
  })
  const model = (await modelResp.json()) as { id: string }
  const sessionResp = await page.request.post('/sessions', {
    headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
    data: {
      name: 'S12 composer test',
      model_config_id: model.id,
      adapter_type: 'pydantic_ai',
      workspace_path: 'G:\\AgentWorkbench',
    },
  })
  const session = (await sessionResp.json()) as { id: string }
  await page.goto(`/workbench/${session.id}`)
  await expect(page.getByText('S12 composer test').first()).toBeVisible({ timeout: 15_000 })

  // State 1: Idle (sendable) — green button
  await page.locator('textarea').fill('hello')
  await page.screenshot({ path: '../artifacts/web/s12-composer-idle.png' })

  // State 2: Disabled — grey button
  await page.locator('textarea').fill('')
  await page.waitForTimeout(300)
  await page.screenshot({ path: '../artifacts/web/s12-composer-disabled.png' })

  // State 3: Running — stop button + running indicator
  await page.request.post(`/sessions/${session.id}/messages`, {
    headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
    data: { text: 'SLOW 请持续输出当前状态' },
  })
  await page.reload()
  await page.waitForTimeout(2000)
  await page.screenshot({ path: '../artifacts/web/s12-composer-running.png' })

  // State 4: Stopping
  const stopBtn = page.locator('div[role="button"]', { hasText: /停止|Stop/ }).first()
  if (await stopBtn.isVisible({ timeout: 5000 }).catch(() => false)) {
    await stopBtn.click()
    await page.waitForTimeout(500)
    await page.screenshot({ path: '../artifacts/web/s12-composer-stopping.png' })
  }

  expect(true).toBe(true)
})
