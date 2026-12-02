import { expect, test } from '@playwright/test'

test.skip(!process.env.AW_WEB_URL, 'requires a real local backend (AW_WEB_URL)')
test.use({ actionTimeout: 20_000 })

test('S7 tasks: list, budget detail, pause/resume and recovery surfaces', async ({ page }) => {
  const consoleErrors: string[] = []
  const apiFailures: string[] = []
  const taskRequests: string[] = []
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
    if (url.pathname.startsWith('/tasks')) taskRequests.push(`${request.method()} ${url.pathname}`)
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
      display_name: `S7 tasks ${stamp}`,
      provider: 'openai',
      base_url: process.env.AW_FAKE_MODEL_URL ?? 'http://127.0.0.1:9123/v1',
      model_id: 'fake-stream',
      context_limit: 16_000,
      max_output: 2_048,
      timeout_s: 60,
      api_key: 's7-local-acceptance-key',
      enabled: true,
    },
  })
  expect(modelResponse.ok()).toBeTruthy()
  const model = (await modelResponse.json()) as { id: string }

  const sessionResponse = await page.request.post('/sessions', {
    headers: authHeaders,
    data: {
      name: `S7 owner ${stamp}`,
      model_config_id: model.id,
      adapter_type: 'pydantic_ai',
      workspace_path: 'G:\\AgentWorkbench',
    },
  })
  expect(sessionResponse.ok()).toBeTruthy()
  const session = (await sessionResponse.json()) as { id: string }

  const taskResponse = await page.request.post('/tasks', {
    headers: authHeaders,
    data: {
      title: `S7 task ${stamp}`,
      goal: 'S7 验收目标：预算与恢复链路',
      owner_session_id: session.id,
      budget: {
        max_tokens: 100,
        max_model_calls: 5,
        max_tool_calls: 5,
        max_wall_seconds: 60,
      },
    },
  })
  expect(taskResponse.ok()).toBeTruthy()

  try {
    await page.goto('/tasks')
    await expect(page.getByText(`S7 task ${stamp}`).first()).toBeVisible({ timeout: 20_000 })
    await expect(page.getByText(/Token/).first()).toBeVisible({ timeout: 20_000 })
    await expect(page.getByText('0 / 100').first()).toBeVisible({ timeout: 20_000 })

    // 真实暂停/恢复：按钮点击必须打到任务端点。
    await page.getByRole('button', { name: /^Pause$|^暂停$/ }).click()
    await expect(page.getByText(/^Paused$|^已暂停$/).first()).toBeVisible({ timeout: 15_000 })
    await page.getByRole('button', { name: /^Resume$|^恢复$/ }).click()
    await expect(page.getByText(/^Running$|^运行中$/).first()).toBeVisible({ timeout: 15_000 })
    expect(taskRequests.some((entry) => entry.includes('/pause'))).toBe(true)
    expect(taskRequests.some((entry) => entry.includes('/resume'))).toBe(true)

    // 恢复与核验页：真实读取三个端点，空态来自后端而非伪造。
    await page.getByRole('tab', { name: /Recovery & verification|恢复与核验/ }).click()
    await expect(page.getByText(/No tasks need recovery|没有需要恢复的任务/)).toBeVisible({
      timeout: 15_000,
    })
    await expect(page.getByText(/No interrupted turns|没有待核验/)).toBeVisible({ timeout: 15_000 })

    await page.screenshot({ path: '../artifacts/web/s7-tasks.png' })

    expect(apiFailures).toEqual([])
    expect(consoleErrors).toEqual([])
  } finally {
    await page.request.delete(`/sessions/${session.id}`, { headers: authHeaders }).catch(() => {})
    await page.request.delete(`/models/${model.id}`, { headers: authHeaders }).catch(() => {})
  }
})
