import { expect, test } from '@playwright/test'

test.skip(!process.env.AW_WEB_URL, 'requires a real local backend (AW_WEB_URL)')
test.use({ actionTimeout: 20_000 })

test('S8 settings: model CRUD with write-only key, probe, agents and runtime surfaces', async ({ page }) => {
  const consoleErrors: string[] = []
  const apiFailures: string[] = []
  const settingsRequests: string[] = []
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
    if (url.pathname.startsWith('/models') || url.pathname.startsWith('/agents')) {
      settingsRequests.push(`${request.method()} ${url.pathname}`)
    }
  })

  await page.goto('/')
  await expect(page.getByText(/Connected|已连接/).first()).toBeVisible({ timeout: 20_000 })
  const token = await page.evaluate(() => window.__AW_BOOTSTRAP__?.token)
  expect(token).toBeTruthy()

  const stamp = Date.now()
  await page.goto('/settings')
  await expect(page.getByRole('tab', { name: /^Models$|^模型$/ })).toBeVisible()

  // ---- 创建模型：API Key 只写不读 -----------------------------------------
  await page.getByRole('button', { name: /Add model|添加模型/ }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog.getByRole('heading', { name: /Add model|添加模型/ })).toBeVisible()
  await dialog.getByPlaceholder(/Display name|显示名称/).fill(`S8 model ${stamp}`)
  await dialog.getByPlaceholder(/Provider|供应商/).fill('openai')
  await dialog.getByPlaceholder('https://api.example.com/v1').fill(process.env.AW_FAKE_MODEL_URL ?? 'http://127.0.0.1:9123/v1')
  await dialog.getByPlaceholder(/Model ID/).fill('fake-stream')
  await dialog.getByPlaceholder(/Context limit|上下文上限/).fill('16000')
  await dialog.getByPlaceholder(/API key/).fill('s8-local-write-only-key')
  await dialog.getByRole('button', { name: /^Save$|^保存$/ }).click()

  await expect(page.getByText(`S8 model ${stamp}`)).toBeVisible({ timeout: 20_000 })
  await expect(page.getByText(/fake-stream/).first()).toBeVisible()
  await expect(settingsRequests).toContain('POST /models')

  const row = page.locator('div.rounded-lg', { hasText: `S8 model ${stamp}` }).last()

  // ---- 编辑：Key 输入框留空且不回显 ---------------------------------------
  await row.getByRole('button', { name: /Edit model|编辑模型/ }).click()
  await expect(dialog.getByText(/Blank keeps the current key|留空保持不变/)).toBeVisible()
  await expect(dialog.locator('input[type="password"]')).toHaveValue('')
  await dialog.getByRole('button', { name: /^Cancel$|^取消$/ }).click()

  // ---- 真实探测：临时 Key 打到 fake 夹具 -----------------------------------
  await row.getByRole('button', { name: /Probe|探测/ }).click()
  const probeDialog = page.getByRole('dialog').last()
  await probeDialog.getByPlaceholder(/API key/).fill('s8-probe-temporary-key')
  await probeDialog.getByRole('button', { name: /^Confirm$|^确认$/ }).click()
  await expect(probeDialog.getByText(/Probe succeeded|探测成功/)).toBeVisible({ timeout: 30_000 })
  expect(settingsRequests).toContain('POST /models/probe')
  await probeDialog.getByRole('button', { name: /^Cancel$|^取消$/ }).click()

  // ---- 停用/删除 -----------------------------------------------------------
  await row.getByRole('button', { name: /Disable|停用/ }).click()
  await expect(page.getByText(/Disabled|已停用/).first()).toBeVisible({ timeout: 15_000 })
  await page.waitForTimeout(800)
  await page.waitForTimeout(800)
  await page.getByTestId('delete-model').first().click()
  await expect(page.locator('div.rounded-lg', { hasText: `S8 model ${stamp}` })).toHaveCount(0, {
    timeout: 15_000,
  })
  expect(settingsRequests.some((entry) => entry.startsWith('DELETE /models/'))).toBe(true)

  // ---- Agent 与运行时页签：真实空态 ----------------------------------------
  await page.getByRole('tab', { name: /^Agents$|^Agent$/ }).click()
  // 套件内其他 spec 的会话会留下隐式 Agent 配置；空态或既有行都证明页签渲染真实数据。
  await expect(
    page.getByText(/No agent profiles|还没有 Agent 配置/).or(page.getByRole('button', { name: /Edit agent|编辑 Agent/ })),
  ).toBeVisible({ timeout: 15_000 })
  await page.getByRole('tab', { name: /^Runtime/ }).click()
  await expect(page.getByText(/Runtime settings|运行时设置/)).toBeVisible({ timeout: 15_000 })
  // 运行时设置来自真实 GET /settings；已配置的键（或空态）都来自后端。
  await expect(
    page.getByText(/topology.layout|No runtime settings|没有运行时设置/).first(),
  ).toBeVisible({ timeout: 15_000 })

  await page.screenshot({ path: '../artifacts/web/s8-settings.png' })

  expect(apiFailures).toEqual([])
  expect(consoleErrors).toEqual([])
})
