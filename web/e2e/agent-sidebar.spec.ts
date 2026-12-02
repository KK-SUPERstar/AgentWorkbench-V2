import { expect, test } from '@playwright/test'

test.skip(!process.env.AW_WEB_URL, 'requires a real local backend (AW_WEB_URL)')
test.use({ actionTimeout: 20_000 })

test('S11 agent sidebar: employee cards, status dots, task popover and recent sessions', async ({ page }) => {
  const consoleErrors: string[] = []
  const apiFailures: string[] = []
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

  await page.goto('/')
  await expect(page.getByText(/Connected|已连接/).first()).toBeVisible({ timeout: 20_000 })

  // 创建 Agent 和 Session 以验证卡片渲染
  const token = await page.evaluate(() => window.__AW_BOOTSTRAP__?.token) as string
  const modelResp = await page.request.post('/models', {
    headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
    data: {
      display_name: 'S11 test model',
      provider: 'openai',
      base_url: process.env.AW_FAKE_MODEL_URL ?? 'http://127.0.0.1:9123/v1',
      model_id: 'fake-stream',
      context_limit: 16000,
      max_output: 2048,
      timeout_s: 60,
      api_key: 's11-key',
      enabled: true,
    },
  })
  const model = (await modelResp.json()) as { id: string }
  const agentResp = await page.request.post('/agents', {
    headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
    data: { name: 'S11 测试 Agent', role: '测试', description: 'E2E 验证用' },
  })
  await agentResp.json()
  const sessionResp = await page.request.post('/sessions', {
    headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
    data: {
      name: 'S11 session',
      model_config_id: model.id,
      adapter_type: 'pydantic_ai',
      workspace_path: 'G:\\AgentWorkbench',
    },
  })
  await sessionResp.json()

  // 刷新页面加载 Agent
  await page.reload()
  await expect(page.getByText(/Connected|已连接/).first()).toBeVisible({ timeout: 20_000 })

  // 导航保留
  await expect(page.getByRole('link', { name: /工作台|Workbench/ })).toBeVisible()
  await expect(page.getByRole('link', { name: /群组|Groups/ })).toBeVisible()
  await expect(page.getByRole('link', { name: /拓扑|Topology/ })).toBeVisible()

  // Agent 员工区
  await expect(page.getByText(/Agent 员工|Agent Employees/)).toBeVisible({ timeout: 15_000 })

  // 筛选按钮
  await expect(page.getByRole('button', { name: /全部|All/ }).first()).toBeVisible()
  await expect(page.getByRole('button', { name: /运行中|Running/ }).first()).toBeVisible()

  // 搜索框
  const searchInput = page.getByPlaceholder(/搜索 Agent|Search agent/)
  await expect(searchInput).toBeVisible()

  // 输入搜索词：无匹配时显示空态
  await searchInput.fill('zzz_no_match')
  await expect(
    page.getByText(/没有匹配|No matching|新建一个会话|Create a session/),
  ).toBeVisible({ timeout: 10_000 })
  await searchInput.fill('')

  // Agent 卡片有头像（Bot 图标容器）
  const agentCards = page.locator('.group.relative')
  const cardCount = await agentCards.count()
  expect(cardCount).toBeGreaterThan(0)

  // 悬停第一个 Agent 卡片显示 Popover
  const firstCard = agentCards.first()
  await firstCard.hover()
  await expect(page.locator('.absolute.left-0.top-full.z-50')).toBeVisible({ timeout: 5_000 })

  // Popover 内有任务或空闲提示
  const popoverText = await page.locator('.absolute.left-0.top-full.z-50').textContent()
  expect(popoverText).toBeTruthy()

  // 移开鼠标关闭 Popover
  await page.mouse.move(0, 0)

  // 最近会话折叠区
  await expect(page.getByRole('button', { name: /最近会话|Recent Sessions/ })).toBeVisible()
  await page.getByRole('button', { name: /最近会话|Recent Sessions/ }).click()
  // 折叠区展开后显示会话列表容器（mt-1 flex flex-col gap-0.5 pb-2）
  await expect(page.locator('.mt-1.flex.flex-col.gap-0\\.5')).toBeVisible({ timeout: 5_000 })

  await page.screenshot({ path: '../artifacts/web/s11-agent-sidebar.png' })

  expect(apiFailures).toEqual([])
  expect(consoleErrors).toEqual([])
})
