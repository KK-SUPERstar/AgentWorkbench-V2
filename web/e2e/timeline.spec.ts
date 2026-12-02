import { expect, test } from '@playwright/test'

test.skip(!process.env.AW_WEB_URL, 'requires a real local backend (AW_WEB_URL)')

test('S4 timeline: streaming, tool card, markdown, details, recovery and paging', async ({
  page,
  context,
}) => {
  const consoleErrors: string[] = []
  const apiFailures: string[] = []
  const conversationRequests: string[] = []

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
    if (url.pathname.startsWith('/conversations/')) {
      conversationRequests.push(`${url.pathname}${url.search}`)
    }
  })

  await page.goto('/')
  await expect(page.getByText(/Connected|已连接/).first()).toBeVisible({ timeout: 20_000 })
  const token = await page.evaluate(() => window.__AW_BOOTSTRAP__?.token)
  expect(token).toBeTruthy()
  const authHeaders = { Authorization: `Bearer ${token}` }

  const fakeBase = process.env.AW_FAKE_MODEL_URL ?? 'http://127.0.0.1:9121/v1'
  const modelResponse = await page.request.post('/models', {
    headers: authHeaders,
    data: {
      display_name: `S4 stream ${Date.now()}`,
      provider: 'openai',
      base_url: fakeBase,
      model_id: 'fake-stream',
      context_limit: 16_000,
      max_output: 2_048,
      timeout_s: 60,
      api_key: 's4-local-acceptance-key',
      enabled: true,
    },
  })
  expect(modelResponse.ok()).toBeTruthy()
  const model = (await modelResponse.json()) as { id: string }

  const sessionName = `S4 timeline ${Date.now()}`
  const sessionResponse = await page.request.post('/sessions', {
    headers: authHeaders,
    data: {
      name: sessionName,
      model_config_id: model.id,
      adapter_type: 'pydantic_ai',
      workspace_path: 'G:\\AgentWorkbench',
    },
  })
  expect(sessionResponse.ok()).toBeTruthy()
  const session = (await sessionResponse.json()) as { id: string; agent_id?: string }
  const sessionId = session.id

  try {
    await page.goto(`/workbench/${sessionId}`)
    await expect(page.getByRole('heading', { name: sessionName })).toBeVisible({ timeout: 20_000 })
    await expect(page.getByText(/还没有消息|No messages yet/).first()).toBeVisible({
      timeout: 20_000,
    })

    const composer = page.getByRole('textbox', { name: /Message the agent|输入消息/ })
    await composer.fill('TOOL 请列出工作区文件')
    await composer.press('Enter')

    // The live overlay must appear from the real WS stream before persistence.
    await page.waitForSelector('[data-live="true"]', { timeout: 15_000 })
    await expect(page.getByText(/工具已执行，这是最终答案/).first()).toBeVisible({
      timeout: 30_000,
    })
    await expect(page.getByText('TOOL 请列出工作区文件').first()).toBeVisible()

    // Real execution event rendered as a foldable tool card.
    const toolCard = page.getByRole('button', { name: /list_files/ }).first()
    await expect(toolCard).toBeVisible({ timeout: 15_000 })
    await toolCard.click()
    await expect(page.getByText(/^(参数|Arguments)$/).first()).toBeVisible()
    await expect(page.getByText(/^(结果|Result)$/).first()).toBeVisible()

    // Message detail reads GET /messages/{id}; direct messages have no deliveries.
    const userMessage = page.locator('[data-message-id]').filter({ hasText: 'TOOL 请列出工作区文件' }).first()
    await userMessage.getByRole('button', { name: /View message details|查看消息详情/ }).click()
    const detail = page.getByRole('dialog')
    await expect(detail.getByRole('heading', { name: /Message details|消息详情/ })).toBeVisible()
    await expect(detail.getByText(/No deliveries|没有投递记录/)).toBeVisible()
    await detail.getByRole('button', { name: /^Close$|^关闭$/ }).first().click()

    // Markdown and code highlighting run on user content with a real copy action.
    await context.grantPermissions(['clipboard-read', 'clipboard-write'])
    const markdown = '**粗体** 和 `inline`\n\n```python\nprint("hi")\n```'
    await composer.fill(markdown)
    await composer.press('Enter')
    const strong = page.locator('strong').filter({ hasText: '粗体' }).first()
    await expect(strong).toBeVisible({ timeout: 15_000 })
    const codeBlock = page.locator('.code-block').filter({ hasText: 'print("hi")' }).first()
    await expect(codeBlock).toBeVisible()
    await codeBlock.hover()
    await codeBlock.getByRole('button', { name: /Copy|复制/ }).click()
    await expect
      .poll(async () => page.evaluate(() => navigator.clipboard.readText()))
      .toContain('print("hi")')

    // Seed enough real turns through the public API to force cursor paging
    // (60 rows per page) while the page stays open and keeps updating.
    const seeds = 31
    for (let index = 0; index < seeds; index += 1) {
      const response = await page.request.post(`/conversations/direct:${sessionId}/messages`, {
        headers: authHeaders,
        data: { content: `seed ${index}` },
      })
      expect(response.ok()).toBeTruthy()
    }
    await expect
      .poll(
        async () => {
          const response = await page.request.get(
            `/conversations/direct:${sessionId}/messages?limit=200`,
            { headers: authHeaders },
          )
          if (!response.ok()) return 0
          const payload = (await response.json()) as { items: { message_id: string }[] }
          return payload.items.length
        },
        { timeout: 120_000, intervals: [1_000, 2_000, 3_000] },
      )
      .toBeGreaterThanOrEqual(66)

    // Reload proves the browser is only a viewer: history is rebuilt from REST.
    await page.reload()
    await expect(page.getByRole('heading', { name: sessionName })).toBeVisible({ timeout: 20_000 })
    await expect(page.getByText('seed 30').first()).toBeVisible({ timeout: 20_000 })

    const timeline = page.getByTestId('message-timeline')
    await expect(timeline).toBeVisible()
    const pagingBefore = conversationRequests.filter((url) => url.includes('before=')).length
    await timeline.evaluate((element) => {
      element.scrollTop = 0
      element.dispatchEvent(new Event('scroll', { bubbles: true }))
    })
    await expect
      .poll(
        () => conversationRequests.filter((url) => url.includes('before=')).length,
        { timeout: 20_000 },
      )
      .toBeGreaterThan(pagingBefore)

    // Back-to-latest returns to the tail without touching execution.
    const jump = page.getByRole('button', { name: /Back to latest|New messages|回到最新|有新消息/ })
    await expect(jump).toBeVisible({ timeout: 10_000 })
    await jump.click()
    await expect(jump).toBeHidden({ timeout: 5_000 })
    await expect(page.getByText('seed 30').first()).toBeVisible()

    // The oldest page is now reachable and still renders real messages.
    await timeline.evaluate((element) => {
      element.scrollTop = 0
      element.dispatchEvent(new Event('scroll', { bubbles: true }))
    })
    await expect(page.getByText('TOOL 请列出工作区文件').first()).toBeVisible({ timeout: 10_000 })

    await page.screenshot({ path: '../artifacts/web/s4-timeline.png' })
    expect(apiFailures).toEqual([])
    expect(consoleErrors).toEqual([])
  } finally {
    const sessionDetail = await page.request.get(`/sessions/${sessionId}`, { headers: authHeaders })
    const created = (await sessionDetail.json()) as { agent_id?: string }
    await page.request.delete(`/sessions/${sessionId}`, { headers: authHeaders })
    if (created.agent_id) {
      await page.request.delete(`/agents/${created.agent_id}`, { headers: authHeaders })
    }
    await page.request.delete(`/models/${model.id}`, { headers: authHeaders })
  }
})
