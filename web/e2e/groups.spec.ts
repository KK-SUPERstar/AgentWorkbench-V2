import { expect, test } from '@playwright/test'

test.skip(!process.env.AW_WEB_URL, 'requires a real local backend (AW_WEB_URL)')
test.use({ actionTimeout: 20_000 })

test('S5 groups: create, relay, interjection, pause/resume, interrupt, mention and verdict', async ({
  page,
}) => {
  test.setTimeout(300_000)
  const consoleErrors: string[] = []
  const apiFailures: string[] = []
  const groupRequests: string[] = []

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
    if (url.pathname.startsWith('/groups')) groupRequests.push(`${request.method()} ${url.pathname}`)
  })

  await page.goto('/')
  await expect(page.getByText(/Connected|已连接/).first()).toBeVisible({ timeout: 20_000 })
  const token = await page.evaluate(() => window.__AW_BOOTSTRAP__?.token)
  expect(token).toBeTruthy()
  const authHeaders = { Authorization: `Bearer ${token}` }

  const fakeBase = process.env.AW_FAKE_MODEL_URL ?? 'http://127.0.0.1:9122/v1'
  const stamp = Date.now()
  const modelResponse = await page.request.post('/models', {
    headers: authHeaders,
    data: {
      display_name: `S5 groups ${stamp}`,
      provider: 'openai',
      base_url: fakeBase,
      model_id: 'fake-stream',
      context_limit: 16_000,
      max_output: 2_048,
      timeout_s: 60,
      api_key: 's5-local-acceptance-key',
      enabled: true,
    },
  })
  expect(modelResponse.ok()).toBeTruthy()
  const model = (await modelResponse.json()) as { id: string }

  const createdSessions: { id: string; name: string }[] = []
  const createdGroups: string[] = []
  const makeSession = async (suffix: string) => {
    const name = `S5 ${suffix} ${stamp}`
    const response = await page.request.post('/sessions', {
      headers: authHeaders,
      data: {
        name,
        model_config_id: model.id,
        adapter_type: 'pydantic_ai',
        workspace_path: 'G:\\AgentWorkbench',
      },
    })
    expect(response.ok()).toBeTruthy()
    const session = (await response.json()) as { id: string }
    createdSessions.push({ id: session.id, name })
    return { id: session.id, name }
  }

  try {
    const user = await makeSession('user')
    const memberA = await makeSession('A')
    const memberB = await makeSession('B')

    const createGroup = async (name: string, objective: string) => {
      await page.goto('/groups')
      await page.getByRole('button', { name: /新建群组|New group/ }).first().click()
      const dialog = page.getByRole('dialog')
      await expect(dialog.getByRole('heading', { name: /新建群组|New group/ })).toBeVisible()
      await dialog.getByPlaceholder(/Group name|群组名称/).fill(name)
      await dialog.getByPlaceholder(/^Objective$|群组目标/).fill(objective)
      for (const session of [user, memberA, memberB]) {
        await dialog.getByRole('checkbox', { name: new RegExp(session.name) }).click()
      }
      await dialog.getByRole('button', { name: /Create group|创建群组/ }).click()
      await expect(page.getByRole('heading', { name, exact: true })).toBeVisible({ timeout: 20_000 })
      const id = page.url().split('/groups/')[1]
      expect(id).toBeTruthy()
      createdGroups.push(id)
      return id
    }

    const composer = () =>
      page.getByRole('textbox', { name: /Message the group|向群组发送消息/ })
    const send = async (text: string) => {
      await composer().fill(text)
      await composer().press('Enter')
    }
    const waitLiveHidden = () => expect(page.locator('[data-live="true"]')).toHaveCount(0, { timeout: 30_000 })

    // ---- 群组一：接力、插话、暂停/恢复、打断、点名 --------------------------
    const groupOne = await createGroup(`S5 接力组 ${stamp}`, 'SLOW 请依次接力说明当前状态')
    await expect(page.getByText(/^Active$|^进行中$/).first()).toBeVisible()

    // 创建后首个发言者按目标真实开跑：live 气泡来自成员会话的真实 WS 状态。
    await expect(page.locator('[data-live="true"]')).toBeVisible({ timeout: 30_000 })
    await expect(page.getByText(/safe interjections wait for the turn boundary|安全插话会在轮次边界处理/).first()).toBeVisible()

    // 真实安全插话：运行中发送 → 入队，等轮次边界优先处理。
    await send('插话：请补充关键风险')
    await expect(page.getByText(/Sent; handled at the next safe boundary|已发送，将在下一个安全边界处理/).first()).toBeVisible({ timeout: 15_000 })
    expect(groupRequests).toContain(`POST /groups/${groupOne}/messages`)

    await waitLiveHidden()

    // 点名：空闲时点名 B，只补一次发言，结束后回到原接力位置。
    await page.getByRole('button', { name: `@${memberB.name}`, exact: true }).click()
    await send('开始接力并点名 B 补充结论')
    await expect(page.getByText('点名补充发言结束，接力回到原位置').first()).toBeVisible({ timeout: 60_000 })

    // B 补充完 → A 恢复接力；A 完成 → B，B 完成 → 回绕 A，出现轮次分隔条。
    await expect(page.locator('[data-group-divider="round"]').first()).toBeVisible({ timeout: 90_000 })
    await expect(page.locator('[data-group-message-id]').filter({ hasText: /流式应答|streaming response/ }).first()).toBeVisible({
      timeout: 60_000,
    })

    // 暂停：当前轮次结束后不再派下一棒；恢复后由用户消息继续接力。
    await expect(page.locator('[data-live="true"]')).toBeVisible({ timeout: 30_000 })
    await page.getByRole('button', { name: /Pause relay|暂停接力/ }).click()
    await expect(page.getByText(/^Paused$|^已暂停$/).first()).toBeVisible({ timeout: 10_000 })
    await waitLiveHidden()
    const pausedCount = await page.locator('[data-group-message-id]').count()
    await page.waitForTimeout(2_000)
    expect(await page.locator('[data-group-message-id]').count()).toBe(pausedCount)
    await page.getByRole('button', { name: /Resume relay|恢复接力/ }).click()
    await expect(page.getByText(/^Active$|^进行中$/).first()).toBeVisible({ timeout: 10_000 })
    await send('恢复后继续接力')
    await expect(page.locator('[data-live="true"]')).toBeVisible({ timeout: 30_000 })

    // 立即打断：真实停止当前轮次并插入用户消息。
    await page.getByRole('button', { name: /Interrupt now|立即打断/ }).click()
    await send('打断并总结当前进展')
    await expect(page.getByText(/Current turn interrupted|已打断当前轮次/).first()).toBeVisible({ timeout: 15_000 })

    // 停止（终态）：时间线只读。
    await page.getByRole('button', { name: /^Stop$|^停止$/ }).click()
    const stopDialog = page.getByRole('alertdialog')
    await expect(stopDialog).toBeVisible()
    await stopDialog.getByRole('button', { name: /^Stop$|^停止$/ }).click()
    await expect(page.getByText(/^Stopped$|^已停止$/).first()).toBeVisible({ timeout: 15_000 })
    await expect(composer()).toBeDisabled()
    expect(groupRequests).toEqual(expect.arrayContaining([
      `POST /groups/${groupOne}/pause`,
      `POST /groups/${groupOne}/resume`,
      `POST /groups/${groupOne}/stop`,
    ]))
    await page.screenshot({ path: '../artifacts/web/s5-groups.png' })

    // 群组一清理，成员会话复用于验收组。
    const deleteFirst = await page.request.delete(`/groups/${groupOne}`, { headers: authHeaders })
    expect(deleteFirst.ok()).toBeTruthy()

    // ---- 群组二：末位成员真实提交 report_verdict -------------------------
    const groupTwo = await createGroup(`S5 验收组 ${stamp}`, 'VERDICT 请完成本轮后提交验收结论')
    await expect(page.locator('[data-live="true"]')).toBeVisible({ timeout: 30_000 })
    await waitLiveHidden()
    await send('VERDICT 开始验收')
    await expect(page.locator('[data-group-divider="verdict"]').first()).toBeVisible({ timeout: 90_000 })
    await expect(page.getByText(/Verdict accepted:|验收通过：/).first()).toBeVisible()
    await expect(page.getByText(/^Accepted$|^已通过$/).first()).toBeVisible()
    await expect(page.getByText(/^Ended$|^已结束$/).first()).toBeVisible()
    await expect(page.getByText(/Ended reason|结束原因/).first()).toBeVisible()
    await page.screenshot({ path: '../artifacts/web/s5-groups-verdict.png' })

    const deleteSecond = await page.request.delete(`/groups/${groupTwo}`, { headers: authHeaders })
    expect(deleteSecond.ok()).toBeTruthy()
    createdGroups.length = 0

    expect(apiFailures).toEqual([])
    expect(consoleErrors).toEqual([])
  } finally {
    for (const groupId of createdGroups) {
      await page.request.delete(`/groups/${groupId}`, { headers: authHeaders }).catch(() => {})
    }
    for (const session of createdSessions) {
      const detail = await page.request.get(`/sessions/${session.id}`, { headers: authHeaders })
      const payload = detail.ok() ? ((await detail.json()) as { agent_id?: string }) : {}
      await page.request.delete(`/sessions/${session.id}`, { headers: authHeaders }).catch(() => {})
      if (payload.agent_id) {
        await page.request.delete(`/agents/${payload.agent_id}`, { headers: authHeaders }).catch(() => {})
      }
    }
    await page.request.delete(`/models/${model.id}`, { headers: authHeaders }).catch(() => {})
  }
})
