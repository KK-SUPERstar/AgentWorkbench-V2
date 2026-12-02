import { expect, test } from '@playwright/test'

test.skip(!process.env.AW_WEB_URL, 'requires a real local backend (AW_WEB_URL)')
test.use({ actionTimeout: 20_000 })

test('S8 memory: ensure space, entry CRUD and empty surfaces', async ({ page }) => {
  const consoleErrors: string[] = []
  const apiFailures: string[] = []
  const memoryRequests: string[] = []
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
    if (url.pathname.startsWith('/memory')) memoryRequests.push(`${request.method()} ${url.pathname}`)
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
      display_name: `S8 memory model ${stamp}`,
      provider: 'openai',
      base_url: process.env.AW_FAKE_MODEL_URL ?? 'http://127.0.0.1:9123/v1',
      model_id: 'fake-stream',
      context_limit: 16_000,
      max_output: 2_048,
      timeout_s: 60,
      api_key: 's8-memory-key',
      enabled: true,
    },
  })
  expect(modelResponse.ok()).toBeTruthy()
  const model = (await modelResponse.json()) as { id: string }

  const sessionResponse = await page.request.post('/sessions', {
    headers: authHeaders,
    data: {
      name: `S8 memory owner ${stamp}`,
      model_config_id: model.id,
      adapter_type: 'pydantic_ai',
      workspace_path: 'G:\\AgentWorkbench',
    },
  })
  expect(sessionResponse.ok()).toBeTruthy()
  const session = (await sessionResponse.json()) as { id: string }

  try {
    await page.goto('/memory')
    await expect(page.getByRole('tab', { name: /^Spaces$|^空间$/ })).toBeVisible()

    // 确保会话空间（真实 POST /memory/spaces）。
    await page.getByRole('button', { name: /Ensure space|确保空间/ }).click()
    const dialog = page.getByRole('dialog')
    await dialog.getByRole('combobox').first().click()
    await page.getByRole('option', { name: /Session|会话/ }).click()
    await dialog.getByRole('combobox').last().click()
    await page.getByRole('option', { name: `S8 memory owner ${stamp}` }).click()
    await dialog.getByRole('button', { name: /^Confirm$|^确认$/ }).click()
    await expect(memoryRequests).toContain('POST /memory/spaces')

    // 新建条目（真实 POST /memory/entries）。
    await page.getByRole('button', { name: /Add entry|添加条目/ }).click()
    await dialog.getByPlaceholder(/Title|标题/).fill(`S8 entry ${stamp}`)
    await dialog.getByPlaceholder(/Content|内容/).fill('S8 记忆内容')
    await dialog.getByRole('button', { name: /^Save$|^保存$/ }).click()
    await expect(page.getByText(`S8 entry ${stamp}`)).toBeVisible({ timeout: 20_000 })
    expect(memoryRequests).toContain('POST /memory/entries')

    // 授权/审计页签的空态或数据都来自后端。
    await page.getByRole('tab', { name: /^Grants$|^授权$/ }).click()
    await expect(page.getByText(/No grants|没有授权/)).toBeVisible({ timeout: 15_000 })
    await page.getByRole('tab', { name: /^Audit$|^审计$/ }).click()
    await expect(page.getByText(/No audit records|没有审计记录/)).toBeVisible({ timeout: 15_000 })

    await page.screenshot({ path: '../artifacts/web/s8-memory.png' })
  } finally {
    await page.request.delete(`/sessions/${session.id}`, { headers: authHeaders }).catch(() => {})
    await page.request.delete(`/models/${model.id}`, { headers: authHeaders }).catch(() => {})
  }

  expect(apiFailures).toEqual([])
  expect(consoleErrors).toEqual([])
})
