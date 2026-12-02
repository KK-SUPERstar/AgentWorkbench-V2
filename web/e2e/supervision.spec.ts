import { expect, test } from '@playwright/test'

test.skip(!process.env.AW_WEB_URL, 'requires a real local backend (AW_WEB_URL)')
test.use({ actionTimeout: 20_000 })

test('S8 supervision: create supervisor, digest, alerts and delete', async ({ page }) => {
  const consoleErrors: string[] = []
  const apiFailures: string[] = []
  const supervisionRequests: string[] = []
  page.on('console', (message) => {
    if (message.type() !== 'error') return
    const text = message.text()
    if (/WebSocket|ERR_INTERNET_DISCONNECTED|Failed to fetch/.test(text)) return
    consoleErrors.push(text)
  })
  page.on('response', (response) => {
    const url = new URL(response.url())
    if (response.status() >= 400 && url.pathname !== '/favicon.ico') {
      apiFailures.push(`${response.status()} ${url.pathname}`)
    }
  })
  page.on('request', (request) => {
    const url = new URL(request.url())
    if (url.pathname.startsWith('/supervisors')) {
      supervisionRequests.push(`${request.method()} ${url.pathname}`)
    }
  })

  await page.goto('/')
  await expect(page.getByText(/Connected|已连接/).first()).toBeVisible({ timeout: 20_000 })
  const token = await page.evaluate(() => window.__AW_BOOTSTRAP__?.token)
  expect(token).toBeTruthy()
  const authHeaders = { Authorization: `Bearer ${token}` }

  const stamp = Date.now()
  const modelResponse = await page.request.post('/models', {
    headers: authHeaders,
    data: {
      display_name: `S8 supervisor model ${stamp}`,
      provider: 'openai',
      base_url: process.env.AW_FAKE_MODEL_URL ?? 'http://127.0.0.1:9123/v1',
      model_id: 'fake-stream',
      context_limit: 16_000,
      max_output: 2_048,
      timeout_s: 60,
      api_key: 's8-supervisor-key',
      enabled: true,
    },
  })
  expect(modelResponse.ok()).toBeTruthy()
  const model = (await modelResponse.json()) as { id: string }

  const sessionResponse = await page.request.post('/sessions', {
    headers: authHeaders,
    data: {
      name: `S8 supervised ${stamp}`,
      model_config_id: model.id,
      adapter_type: 'pydantic_ai',
      workspace_path: 'G:\\AgentWorkbench',
    },
  })
  expect(sessionResponse.ok()).toBeTruthy()
  const session = (await sessionResponse.json()) as { id: string; name: string }

  try {
    await page.goto('/supervision')
    await expect(page.getByRole('button', { name: /Add supervisor|新建监督器/ })).toBeVisible()

    await page.getByRole('button', { name: /Add supervisor|新建监督器/ }).click()
    const dialog = page.getByRole('dialog')
    await dialog.getByPlaceholder(/Name|名称/).fill(`S8 supervisor ${stamp}`)
    await dialog.getByRole('combobox').first().click()
    await page.getByRole('option', { name: `S8 supervisor model ${stamp}` }).click()
    await dialog.locator('label', { hasText: session.name }).click()
    await dialog.getByRole('button', { name: /^Save$|^保存$/ }).click()

    await expect(page.getByText(`S8 supervisor ${stamp}`).first()).toBeVisible({ timeout: 20_000 })
    expect(supervisionRequests).toContain('POST /supervisors')

    // 选中后读取真实摘要与告警端点。
    await page.locator('button', { hasText: `S8 supervisor ${stamp}` }).first().click()
    await expect(page.getByText(/Digest|摘要/)).toBeVisible({ timeout: 15_000 })
    // 摘要来自真实 GET /supervisors/{id}/digest，内容是后端 Runtime 记录。
    await expect(page.getByText(/Runtime|状态=/i).first()).toBeVisible({ timeout: 15_000 })
    await expect(page.getByText(/Global alert stream|全局告警流/)).toBeVisible({ timeout: 15_000 })
    await expect(page.getByText(/No alerts|没有告警/).first()).toBeVisible({ timeout: 15_000 })

    // 删除（二次确认）。
    const row = page.locator('button', { hasText: `S8 supervisor ${stamp}` }).first()
    await row.getByRole('button', { name: /Delete|删除/ }).click()
    const confirmDialog = page.getByRole('alertdialog')
    await expect(confirmDialog).toBeVisible()
    await confirmDialog.getByRole('button', { name: /^Delete$|^删除$/ }).click()
    // 监督配置行消失；监督会话本身保留（侧栏仍在，符合后端语义）。
    await expect(
      page.locator('section button', { hasText: `S8 supervisor ${stamp}` }),
    ).toHaveCount(0, { timeout: 15_000 })
    expect(supervisionRequests.some((entry) => entry.startsWith('DELETE /supervisors/'))).toBe(true)

    await page.screenshot({ path: '../artifacts/web/s8-supervision.png' })

    expect(apiFailures).toEqual([])
    expect(consoleErrors).toEqual([])
  } finally {
    await page.request.delete(`/sessions/${session.id}`, { headers: authHeaders }).catch(() => {})
    await page.request.delete(`/models/${model.id}`, { headers: authHeaders }).catch(() => {})
  }
})
