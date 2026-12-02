import { expect, test } from '@playwright/test'

test.skip(
  !process.env.AW_WEB_URL || !process.env.AW_LIFECYCLE,
  'requires a real local backend (AW_WEB_URL) and explicit opt-in (AW_LIFECYCLE=1); it shuts the backend down',
)
test.use({ actionTimeout: 20_000 })

test('S10 lifecycle: backend-independent agent execution across refresh, close, reconnect and multi-client', async ({ browser }) => {
  const consoleErrors: string[] = []
  const apiFailures: string[] = []
  const evidence: Record<string, unknown> = {}

  const base = process.env.AW_WEB_URL!
  const fakeBase = process.env.AW_FAKE_MODEL_URL ?? 'http://127.0.0.1:9123/v1'

  const context = await browser.newContext()
  const page = await context.newPage()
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

  let cachedToken = ''
  const token = async () => {
    if (!cachedToken) cachedToken = (await page.evaluate(() => window.__AW_BOOTSTRAP__?.token)) as string
    return cachedToken
  }
  const authHeaders = async () => ({ Authorization: `Bearer ${await token()}` })
  const api = async (path: string, init?: RequestInit) => {
    const headers = {
      ...(await authHeaders()),
      ...((init?.headers as Record<string, string>) ?? {}),
    }
    const response =
      init?.method === 'POST' || init?.method === 'PATCH' || init?.method === 'PUT'
        ? await page.request.fetch(`${base}${path}`, {
            ...init,
            headers,
            data: init?.body,
          } as Parameters<typeof page.request.fetch>[1])
        : await page.request.fetch(`${base}${path}`, {
            headers,
          } as Parameters<typeof page.request.fetch>[1])
    return { ok: response.ok(), status: response.status(), body: await response.json().catch(() => null) }
  }

  const createSession = async (name: string) => {
    const model = (await api('/models', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        display_name: `S10 model ${name}`,
        provider: 'openai',
        base_url: fakeBase,
        model_id: 'fake-stream',
        context_limit: 16_000,
        max_output: 2_048,
        timeout_s: 60,
        api_key: 's10-lifecycle-key',
        enabled: true,
      }),
    })).body as { id: string }
    const created = (await api('/sessions', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        name,
        model_config_id: model.id,
        adapter_type: 'pydantic_ai',
        workspace_path: 'G:\\AgentWorkbench',
      }),
    })).body as { id: string }
    return { session: created, model }
  }

  const sendSlow = async (sessionId: string) => {
    const result = await api(`/sessions/${sessionId}/messages`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text: 'SLOW 请持续输出当前状态' }),
    })
    return result
  }

  const waitTurnDone = async (sessionId: string, timeoutMs = 30_000) => {
    const deadline = Date.now() + timeoutMs
    let last: Record<string, unknown> | null = null
    while (Date.now() < deadline) {
      const detail = (await api(`/sessions/${sessionId}`)).body as {
        status?: string
        latest_error?: { message?: string } | null
      }
      last = detail as Record<string, unknown>
      if (detail.status === 'idle' && !detail.latest_error) return detail
      await new Promise((resolve) => setTimeout(resolve, 500))
    }
    throw new Error(`turn did not finish: ${JSON.stringify(last)}`)
  }

  try {
    // ---- 1. 打开页面，连接后端 ---------------------------------------------
    await page.goto('/')
    await expect(page.getByText(/Connected|已连接/).first()).toBeVisible({ timeout: 20_000 })
    const info = (await api('/system/info')).body as { pid?: number; owner?: string }
    evidence.backendPid = info.pid
    evidence.owner = info.owner ?? 'unknown'

    // ---- 2. 启动一个持续执行的 Agent 任务 ---------------------------------
    const { session } = await createSession('S10 lifecycle')
    evidence.sessionId = session.id
    await sendSlow(session.id)
    const detail = (await api(`/sessions/${session.id}`)).body as { status?: string }
    evidence.statusWhileStreaming = detail.status
    expect(['running', 'tool', 'queued']).toContain(detail.status)

    // ---- 3. 刷新浏览器，Agent 继续运行 -------------------------------------
    await page.reload()
    await expect(page.getByText(/Connected|已连接/).first()).toBeVisible({ timeout: 20_000 })
    const afterRefresh = (await api(`/sessions/${session.id}`)).body as { status?: string }
    evidence.statusAfterRefresh = afterRefresh.status
    expect(['running', 'tool', 'queued', 'idle']).toContain(afterRefresh.status)
    const completedWhilePageOpen = await waitTurnDone(session.id)
    evidence.turnFinishedWhilePageOpen = completedWhilePageOpen.status

    // ---- 4. 新任务运行中关闭浏览器，Agent 继续 -----------------------------
    await sendSlow(session.id)
    await page.waitForTimeout(600) // 让轮次真正开始
    await page.close()
    const closedAt = Date.now()
    evidence.browserClosedAt = closedAt
    const page2 = await context.newPage()
    const completedAfterClose = await waitTurnDone(session.id, 30_000)
    evidence.turnFinishedAfterBrowserClose = completedAfterClose.status
    evidence.closeToFinishMs = Date.now() - closedAt

    // ---- 5. 重新打开：恢复会话与进度 ---------------------------------------
    await page2.goto('/')
    await expect(page2.getByText(/Connected|已连接/).first()).toBeVisible({ timeout: 20_000 })
    await expect(page2.getByText('S10 lifecycle').first()).toBeVisible({ timeout: 20_000 })
    const history = (await api(`/sessions/${session.id}/messages?limit=50`)).body as {
      items?: Array<{ role?: string; content?: string }>
    }
    evidence.restoredMessages = (history.items ?? []).length
    expect((history.items ?? []).length).toBeGreaterThan(0)

    // ---- 6. 主动断开 WebSocket，Agent 不受影响 -----------------------------
    await page2.context().setOffline(true)
    // 离线模拟同时阻断健康探测与 WS：任一降级即证明客户端感知断连。
    await expect(
      page2.getByText(/Reconnecting|正在重连|Backend offline|后端离线/).first(),
    ).toBeVisible({ timeout: 20_000 })
    await sendSlow(session.id)
    await page2.context().setOffline(false)
    await expect(page2.getByText(/Connected|已连接/).first()).toBeVisible({ timeout: 20_000 })
    const afterWsOutage = await waitTurnDone(session.id, 30_000)
    evidence.turnFinishedAfterWsOutage = afterWsOutage.status

    // ---- 7/8. 两个标签页状态一致 -------------------------------------------
    const page3 = await context.newPage()
    await page3.goto('/')
    await expect(page3.getByText('S10 lifecycle').first()).toBeVisible({ timeout: 20_000 })
    const statusInTab3 = (await api(`/sessions/${session.id}`)).body as { status?: string }
    evidence.statusInSecondClient = statusInTab3.status
    expect(statusInTab3.status).toBe('idle')

    // ---- 9. 一个客户端关闭，另一个继续工作 ---------------------------------
    await sendSlow(session.id)
    await page3.waitForTimeout(600)
    await page3.close()
    const completedFromTab2 = await waitTurnDone(session.id, 30_000)
    evidence.turnFinishedAfterOtherClientClose = completedFromTab2.status
    await expect(page2.getByText('S10 lifecycle').first()).toBeVisible()

    // ---- 10. 后端真正停止：显示离线而非 Agent 失败 --------------------------
    await page2.context().setOffline(false)
    // shutdown 之前不得有 API 失败。
    evidence.apiFailuresBeforeShutdown = apiFailures.length
    expect(apiFailures).toEqual([])
    const shutdown = await api('/system/shutdown', { method: 'POST' })
    evidence.shutdownStatus = shutdown.status
    expect(shutdown.ok).toBe(true)
    await expect(page2.getByText(/Backend offline|后端离线/).first()).toBeVisible({
      timeout: 30_000,
    })

    await page2.screenshot({ path: '../artifacts/web/s10-lifecycle.png' })
    console.log('LIFECYCLE_EVIDENCE', JSON.stringify(evidence))
    expect(consoleErrors).toEqual([])
  } finally {
    await context.close().catch(() => {})
  }
})
