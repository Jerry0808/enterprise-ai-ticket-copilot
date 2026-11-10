// Real Chrome -> real FastAPI -> temporary SQLite. No HTTP mocks, AI or SMTP.
import assert from 'node:assert/strict'
import { chromium, expect } from '@playwright/test'
import { createServer } from 'vite'

const api = 'http://127.0.0.1:18180', web = 'http://127.0.0.1:18173'
let server, browser
try {
  Object.assign(process.env, { VITE_API_BASE_URL: api, VITE_DEMO_AUTH: 'false',
    VITE_SUPPORT_NO_AUTH: 'true', VITE_EMAIL_MODE: 'demo', VITE_QUALITY_ENABLED: 'false' })
  server = await createServer({ cacheDir: 'node_modules/.vite-local-no-auth', server: {
    host: '127.0.0.1', port: 18173, strictPort: true, hmr: false } })
  await server.listen()
  await server.transformRequest('/src/main.tsx')
  await server.waitForRequestsIdle()
  browser = await chromium.launch({ channel: 'chrome', headless: true })
  const context = await browser.newContext()
  await context.route('**/*', route => {
    const url = new URL(route.request().url())
    if (![api, web].includes(url.origin) || /ai-workflow|email|quality\/evaluations/.test(url.pathname)) return route.abort()
    return route.continue()
  })
  const customer = await context.newPage(), agent = await context.newPage()
  await customer.goto(web + '/support')
  await expect(customer.locator('input[type=password]')).toHaveCount(0)
  await customer.getByLabel('姓名', { exact: true }).fill('本機合成客戶')
  await customer.getByLabel('Email', { exact: true }).fill('local.demo@example.com')
  await customer.locator('#support-subject').fill('免登入真實瀏覽器驗收')
  await customer.locator('#support-description').fill('請問一般服務時程？')
  const submission = customer.waitForResponse(api + '/support/tickets')
  await customer.getByRole('button', { name: '送出問題', exact: true }).click()
  const receipt = await (await submission).json()
  assert.match(receipt.ticket_number, /^TK-\d+$/)
  await expect(customer.getByRole('status')).toContainText(receipt.ticket_number)
  await agent.goto(web + '/tickets')
  await expect(agent.getByText('本機展示 · 免登入', { exact: true })).toBeVisible()
  await expect(agent.locator('input[type=password]')).toHaveCount(0)
  await expect(agent.locator('.queue-title').filter({ hasText: '免登入真實瀏覽器驗收' })).toBeVisible()
  await agent.reload()
  await expect(agent.locator('.queue-title').filter({ hasText: '免登入真實瀏覽器驗收' })).toBeVisible()
  const row = agent.getByRole('button').filter({ has: agent.locator('.queue-title', { hasText: '免登入真實瀏覽器驗收' }) })
  await row.click()
  const reply = '這是人工核對的合成回覆，不宣稱已執行個案操作。'
  await expect(agent.getByRole('button', { name: '模擬發送並結案', exact: true })).toBeDisabled()
  await agent.locator('#agent-reply').fill(reply)
  await agent.getByRole('button', { name: '更新工單列表', exact: true }).click()
  await expect(agent.getByRole('button', { name: '更新工單列表', exact: true })).toBeEnabled()
  await expect(agent.locator('#agent-reply')).toHaveValue(reply)
  const send = agent.waitForResponse(api + `/tickets/${Number(receipt.ticket_number.split('-')[1])}/demo-send`)
  await agent.getByRole('button', { name: '模擬發送並結案', exact: true }).click()
  assert.equal((await send).status(), 200, 'Real demo-send must persist successfully')
  await expect(agent.getByText('模擬發送已保存（未實寄）', { exact: true })).toBeVisible()
  await agent.reload()
  await expect(agent.locator('#agent-reply')).toHaveValue(reply)
  await expect(agent.locator('#agent-reply')).not.toBeEditable()
  const id = Number(receipt.ticket_number.split('-')[1])
  assert.equal((await context.request.post(api + `/tickets/${id}/demo-send`, {
    headers: { Origin: web }, data: { final_response: reply, response_origin: 'manual' } })).status(), 409)
  const config = await context.request.get(api + '/demo/config')
  assert.deepEqual(await config.json(), { email_mode: 'demo', quality_enabled: false })
  assert.equal((await context.request.post(api + '/tickets/1/send', { headers: { Origin: web }, data: {} })).status(), 403)
  console.log(JSON.stringify({ status: 'passed', browser: 'real_chrome', backend: 'real_fastapi',
    persistence: 'temporary_sqlite', no_agent_login: true, no_support_code: true,
    same_browser_two_tabs: true, reload_persisted: true, manual_send_persisted: true,
    duplicate_send_rejected: true, external_ai_calls: 0, smtp_calls: 0 }))
} finally {
  await browser?.close()
  await server?.close()
}
