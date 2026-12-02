import { expect, test } from '@playwright/test'

test.skip(!process.env.AW_WEB_URL, 'requires a real local backend (AW_WEB_URL)')

test('S3 shell: tabs, dialogs, resizable panels and WS resync', async ({ page, context }, testInfo) => {
  const consoleErrors: string[] = []
  const apiFailures: string[] = []
  let sessionRequests = 0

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
    if (new URL(request.url()).pathname === '/sessions') sessionRequests += 1
  })

  await page.goto('/')
  await expect(page.getByText(/Connected|已连接/).first()).toBeVisible({ timeout: 20_000 })

  const token = await page.evaluate(() => window.__AW_BOOTSTRAP__?.token)
  expect(token).toBeTruthy()
  const authHeaders = { Authorization: `Bearer ${token}` }

  // A fresh data dir has no model config, and the backend contract requires a
  // real one before a session exists. Seed it through the public API so the
  // UI flow below still exercises genuine create/select behaviour.
  const modelName = `S3 probe ${Date.now()}`
  const modelResponse = await page.request.post('/models', {
    headers: authHeaders,
    data: {
      display_name: modelName,
      provider: 'openai-compatible',
      base_url: 'http://127.0.0.1:9/v1',
      model_id: 's3-probe',
      enabled: true,
    },
  })
  expect(modelResponse.ok()).toBeTruthy()
  const model = (await modelResponse.json()) as { id: string }

  const name = `S3 shell ${Date.now()}`
  await page.getByRole('button', { name: /New session|新建会话/ }).first().click()
  const createDialog = page.getByRole('dialog')
  await expect(createDialog).toBeVisible()
  await createDialog.getByLabel(/Session name|会话名称/).fill(name)
  await createDialog.getByRole('combobox').first().click()
  await page.getByRole('option', { name: modelName }).click()
  await createDialog.getByRole('button', { name: /Create and open|创建并打开/ }).click()

  await expect(page.getByRole('heading', { name })).toBeVisible()
  await expect(page).toHaveURL(/\/workbench\/sess_/)
  const sessionId = page.url().split('/').pop() ?? ''
  expect(sessionId).toMatch(/^sess_/)
  await expect(page.getByText(name).first()).toBeVisible()

  // Command palette is a real global entry point, not a static hint.
  await page.keyboard.press('Control+k')
  const palette = page.getByRole('dialog')
  await expect(palette).toBeVisible()
  await page.keyboard.type('diagnostics')
  await page.keyboard.press('Enter')
  await expect(page.getByText(/System diagnostics|系统诊断/).first()).toBeVisible()
  await expect(page.getByText(/Backend health|后端健康/).first()).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByText(/System diagnostics|系统诊断/)).toHaveCount(0)

  // Session info reads the real session and renames it through PATCH /sessions/{id}.
  await page.getByRole('button', { name: /Session info|会话信息/ }).first().click()
  const info = page.getByRole('dialog')
  await expect(info.getByText(sessionId).first()).toBeVisible()
  const renamed = `${name} renamed`
  await info.getByLabel(/Session name|会话名称/).fill(renamed)
  await info.getByRole('button', { name: /^Save$|^保存$/ }).click()
  await expect(page.getByText(/^Saved$|^已保存$/).first()).toBeVisible()

  // Permission dialog toggles a real grant and revokes it again.
  await info.getByRole('button', { name: /^Permissions$|^权限$/ }).click()
  const permissions = page.getByRole('dialog')
  await expect(permissions.getByText(/Permission matrix|权限矩阵/).first()).toBeVisible()
  const readSwitch = permissions.getByRole('switch', { name: /^Read$|^读取$/ })
  await expect(readSwitch).toBeChecked()
  await readSwitch.click()
  await expect(page.getByText(/Revoked: Read|已撤销：读取/).first()).toBeVisible()
  await expect(readSwitch).not.toBeChecked()
  await readSwitch.click()
  await expect(page.getByText(/Granted: Read|已授予：读取/).first()).toBeVisible()
  await expect(readSwitch).toBeChecked()
  await page.keyboard.press('Escape')
  await page.keyboard.press('Escape')
  await expect(page.getByRole('heading', { name: renamed })).toBeVisible()

  // Panel edges resize by keyboard and persist in the layout store.
  const sidebarHandle = page.getByRole('separator', { name: /Resize session sidebar|调整会话侧栏宽度/ })
  const inspectorHandle = page.getByRole('separator', { name: /Resize inspector|调整检查器宽度/ })
  const sidebarBefore = Number(await sidebarHandle.getAttribute('aria-valuenow'))
  const inspectorBefore = Number(await inspectorHandle.getAttribute('aria-valuenow'))
  await sidebarHandle.focus()
  await page.keyboard.press('ArrowRight')
  await inspectorHandle.focus()
  await page.keyboard.press('ArrowLeft')
  await expect(sidebarHandle).toHaveAttribute('aria-valuenow', String(sidebarBefore + 16))
  await expect(inspectorHandle).toHaveAttribute('aria-valuenow', String(inspectorBefore + 16))

  await page.reload()
  await expect(page.getByRole('heading', { name: renamed })).toBeVisible({ timeout: 20_000 })
  await expect(
    page.getByRole('separator', { name: /Resize session sidebar|调整会话侧栏宽度/ }),
  ).toHaveAttribute('aria-valuenow', String(sidebarBefore + 16))
  await expect(
    page.getByRole('separator', { name: /Resize inspector|调整检查器宽度/ }),
  ).toHaveAttribute('aria-valuenow', String(inspectorBefore + 16))

  // Dropping the event stream only changes connection state; reconnecting
  // refetches snapshots instead of replaying events.
  const requestsBeforeOffline = sessionRequests
  await context.setOffline(true)
  // 离线会同时阻断健康探测与 WS：状态栏最终显示「后端离线」，退避窗口内为「重连中」。
  await expect(
    page.getByText(/Disconnected|已断开|Reconnecting|正在重连|Backend offline|后端离线/).first(),
  ).toBeVisible({ timeout: 65_000 })
  await context.setOffline(false)
  await expect(page.getByText(/Connected|已连接/).first()).toBeVisible({ timeout: 40_000 })
  await expect.poll(() => sessionRequests, { timeout: 20_000 }).toBeGreaterThan(requestsBeforeOffline)

  await page.screenshot({ path: testInfo.outputPath('s3-shell.png'), fullPage: true })
  expect(apiFailures).toEqual([])
  expect(consoleErrors).toEqual([])

  const sessionResponse = await page.request.get(`/sessions/${sessionId}`, { headers: authHeaders })
  const createdSession = (await sessionResponse.json()) as { agent_id?: string }
  const deleteSession = await page.request.delete(`/sessions/${sessionId}`, { headers: authHeaders })
  expect(deleteSession.ok()).toBeTruthy()
  if (createdSession.agent_id) {
    const deleteAgent = await page.request.delete(`/agents/${createdSession.agent_id}`, {
      headers: authHeaders,
    })
    expect(deleteAgent.ok()).toBeTruthy()
  }
  const deleteModel = await page.request.delete(`/models/${model.id}`, { headers: authHeaders })
  expect(deleteModel.ok()).toBeTruthy()
})
