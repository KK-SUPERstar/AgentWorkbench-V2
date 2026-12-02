import { expect, test } from '@playwright/test'

test.skip(!process.env.AW_WEB_URL, 'requires a real local backend (AW_WEB_URL)')
test.use({ actionTimeout: 20_000 })

test('S6 topology: nodes, connect-mode collaboration, drag persistence and lifecycle', async ({ page }) => {
  const consoleErrors: string[] = []
  const apiFailures: string[] = []
  const layoutSaves: string[] = []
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
    if (request.method() === 'PUT' && request.url().includes('/settings/topology.layout')) {
      layoutSaves.push(request.url())
    }
  })

  await page.goto('/')
  await expect(page.getByText(/Connected|已连接/).first()).toBeVisible({ timeout: 20_000 })
  const token = await page.evaluate(() => window.__AW_BOOTSTRAP__?.token)
  expect(token).toBeTruthy()
  const authHeaders = { Authorization: `Bearer ${token}` }

  const fakeBase = process.env.AW_FAKE_MODEL_URL ?? 'http://127.0.0.1:9123/v1'
  const stamp = Date.now()
  const modelResponse = await page.request.post('/models', {
    headers: authHeaders,
    data: {
      display_name: `S6 topology ${stamp}`,
      provider: 'openai',
      base_url: fakeBase,
      model_id: 'fake-stream',
      context_limit: 16_000,
      max_output: 2_048,
      timeout_s: 60,
      api_key: 's6-local-acceptance-key',
      enabled: true,
    },
  })
  expect(modelResponse.ok()).toBeTruthy()
  const model = (await modelResponse.json()) as { id: string }

  const createdSessions: { id: string; name: string }[] = []
  const makeSession = async (suffix: string) => {
    const name = `S6 ${suffix} ${stamp}`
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
    const first = await makeSession('A')
    const second = await makeSession('B')
    await makeSession('C')

    await page.goto('/topology')
    await expect(page.getByRole('heading', { name: /Collaboration topology|协作拓扑/ })).toBeVisible()
    await expect(
      page.getByText(new RegExp(`${3} nodes`)).first(),
    ).toBeVisible({ timeout: 20_000 })
    await expect(page.locator('.react-flow__node')).toHaveCount(3, { timeout: 20_000 })

    // ---- 连线模式：点击两个节点 → 协作构建器预填 → 真实创建协作 -------------
    await page.getByRole('button', { name: /Connect mode|连线模式/ }).click()
    const nodeByName = (name: string) => page.locator('.react-flow__node', { hasText: name })
    await nodeByName(first.name).click()
    await nodeByName(second.name).click()
    const dialog = page.getByRole('dialog')
    await expect(dialog.getByRole('heading', { name: /Create collaboration graph|创建协作图/ })).toBeVisible()
    await expect(dialog.getByText(first.name).first()).toBeVisible()
    await expect(dialog.getByText(second.name).first()).toBeVisible()
    await dialog.locator('textarea').fill('TOOL 协作目标：交换状态')
    await dialog.getByRole('button', { name: /Start collaboration|启动协作/ }).click()

    // 协作出现在侧栏与副标题；one_way → 恰有一条有向边。
    await expect(page.getByText(/Collaboration link|协作连接/)).toBeVisible({ timeout: 20_000 })
    await expect(page.getByText(/1 directed edge|1 条有向边/).first()).toBeVisible({ timeout: 20_000 })
    await expect(page.getByText(/running|运行中/).first()).toBeVisible({ timeout: 20_000 })
    await expect(page.locator('.react-flow__edge')).toHaveCount(1, { timeout: 20_000 })

    // ---- 拖拽节点 → 布局防抖落库 → 刷新后位置保留 ---------------------------
    const boxesBefore = await page.evaluate(() =>
      Object.fromEntries(
        Array.from(document.querySelectorAll('.react-flow__node')).map((outer) => {
          const inner = outer.querySelector('[data-session-id]')
          const rect = outer.getBoundingClientRect()
          return [inner?.getAttribute('data-session-id'), { x: rect.x, y: rect.y }]
        }),
      ),
    )
    // Controls/MiniMap/hint overlays can cover a node centre; pick a node whose
    // centre is actually the drag target.
    const dragPoint = await page.evaluate(() => {
      for (const node of Array.from(document.querySelectorAll('.react-flow__node'))) {
        const rect = node.getBoundingClientRect()
        const cx = rect.x + rect.width / 2
        const cy = rect.y + rect.height / 2
        const hit = document.elementFromPoint(cx, cy)
        if (hit && (hit === node || node.contains(hit))) return { x: cx, y: cy }
      }
      return null
    })
    expect(dragPoint).toBeTruthy()
    await page.mouse.move(dragPoint!.x, dragPoint!.y)
    await page.mouse.down()
    await page.mouse.move(dragPoint!.x + 160, dragPoint!.y + 110, { steps: 10 })
    await page.mouse.up()
    await expect
      .poll(() => layoutSaves.length, { timeout: 10_000 })
      .toBeGreaterThan(0)
    const saved = await page.request.get('/settings/topology.layout', { headers: authHeaders })
    expect(saved.ok()).toBeTruthy()
    const savedValue = ((await saved.json()) as { value?: string }).value
    expect(savedValue).toBeTruthy()
    const savedLayout = JSON.parse(savedValue as string) as Record<string, { x: number; y: number }>
    const draggedId = Object.keys(boxesBefore)[0]
    const draggedBefore = boxesBefore[draggedId]
    const draggedNow = await page.evaluate((id) => {
      const inner = document.querySelector(`[data-session-id="${id}"]`)
      const outer = inner?.closest('.react-flow__node')
      if (!outer) return null
      const rect = outer.getBoundingClientRect()
      return { x: rect.x, y: rect.y }
    }, draggedId)
    expect(draggedNow).toBeTruthy()
    expect(
      Math.abs(draggedNow!.x - draggedBefore.x) > 60 || Math.abs(draggedNow!.y - draggedBefore.y) > 60,
    ).toBe(true)
    expect(savedLayout[draggedId]).toBeDefined()

    await page.reload()
    await expect(page.locator('.react-flow__node')).toHaveCount(3, { timeout: 20_000 })
    await expect(page.locator('.react-flow__edge')).toHaveCount(1, { timeout: 20_000 })
    const boxesAfter = await page.evaluate(() =>
      Object.fromEntries(
        Array.from(document.querySelectorAll('.react-flow__node')).map((outer) => {
          const inner = outer.querySelector('[data-session-id]')
          const rect = outer.getBoundingClientRect()
          return [inner?.getAttribute('data-session-id'), { x: rect.x, y: rect.y }]
        }),
      ),
    )
    // The canvas may re-pan on reload; compare the dragged node against the
    // median shift of the other nodes so a pure pan cannot fake persistence.
    const otherIds = Object.keys(boxesBefore).filter((id) => id !== draggedId)
    const shifts = otherIds.map((id) => ({
      x: (boxesAfter[id]?.x ?? 0) - (boxesBefore[id]?.x ?? 0),
      y: (boxesAfter[id]?.y ?? 0) - (boxesBefore[id]?.y ?? 0),
    }))
    const medianX = shifts.map((s) => s.x).sort((a, b) => a - b)[Math.floor(shifts.length / 2)]
    const medianY = shifts.map((s) => s.y).sort((a, b) => a - b)[Math.floor(shifts.length / 2)]
    const draggedShiftX = (boxesAfter[draggedId]?.x ?? 0) - draggedBefore.x
    const draggedShiftY = (boxesAfter[draggedId]?.y ?? 0) - draggedBefore.y
    expect(Math.abs(draggedShiftX - medianX) > 40 || Math.abs(draggedShiftY - medianY) > 40).toBe(true)

    // ---- 实时状态：真实轮次让节点徽标 Running → Idle ------------------------
    const liveResponse = await page.request.post(`/sessions/${first.id}/messages`, {
      headers: authHeaders,
      data: { text: 'SLOW 请说明当前状态' },
    })
    expect(liveResponse.ok()).toBeTruthy()
    const liveNode = nodeByName(first.name)
    await expect(liveNode.getByText(/running|运行中/)).toBeVisible({ timeout: 20_000 })
    await expect(liveNode.getByText(/idle|空闲/)).toBeVisible({ timeout: 60_000 })

    // ---- 协作生命周期：暂停 → 恢复 → 确认结束 -------------------------------
    await page
      .getByRole('button', { name: new RegExp(`${first.name}.*→.*${second.name}`) })
      .click()
    await expect(page.getByText(/Collaboration link|协作连接/)).toBeVisible({ timeout: 10_000 })
    await page.getByRole('button', { name: /Pause|暂停/ }).click()
    await expect(page.getByText(/paused|已暂停/i).first()).toBeVisible({ timeout: 15_000 })
    await page.getByRole('button', { name: /Resume|恢复/ }).first().click()
    await expect(page.getByText(/running|运行中/).first()).toBeVisible({ timeout: 15_000 })
    await page.getByRole('button', { name: /^Stop collaboration$|^结束协作$/ }).first().click()
    const stopDialog = page.getByRole('alertdialog')
    await expect(stopDialog).toBeVisible()
    await stopDialog.getByRole('button', { name: /^Stop collaboration$|^结束协作$/ }).click()
    await expect(page.getByText(/stopped|已停止/i).first()).toBeVisible({ timeout: 15_000 })

    await page.screenshot({ path: '../artifacts/web/s6-topology.png' })

    expect(apiFailures).toEqual([])
    expect(consoleErrors).toEqual([])
  } finally {
    for (const session of createdSessions) {
      await page.request.delete(`/sessions/${session.id}`, { headers: authHeaders }).catch(() => {})
      const detail = await page.request.get(`/sessions/${session.id}`, { headers: authHeaders })
      const payload = detail.ok() ? ((await detail.json()) as { agent_id?: string }) : {}
      if (payload.agent_id) {
        await page.request.delete(`/agents/${payload.agent_id}`, { headers: authHeaders }).catch(() => {})
      }
    }
    await page.request.delete(`/models/${model.id}`, { headers: authHeaders }).catch(() => {})
  }
})
