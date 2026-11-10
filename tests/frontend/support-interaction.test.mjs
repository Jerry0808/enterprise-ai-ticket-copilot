// Real browser interactions with explicitly mocked HTTP responses; no paid APIs.
import assert from 'node:assert/strict'
import { before, after, test } from 'node:test'
import { chromium, expect } from '@playwright/test'
import { createServer } from 'vite'
import { mkdir } from 'node:fs/promises'

let server, browser, baseURL
const apiURL = 'http://127.0.0.1:19882'
before(async () => {
  process.env.VITE_API_BASE_URL = apiURL
  process.env.VITE_DEMO_AUTH = 'true'
  server = await createServer({ server: { host: '127.0.0.1', port: 0, hmr: false } })
  await server.listen()
  baseURL = `http://127.0.0.1:${server.httpServer.address().port}`
  await server.transformRequest('/src/main.tsx')
  await server.waitForRequestsIdle()
  browser = await chromium.launch({ channel: 'chrome', headless: true })
})
after(async () => { await browser?.close(); await server?.close() })
async function fixture(handler = route => route.fulfill({ status: 201, json: { ticket_number: 'TK-0201' } })) {
  const context = await browser.newContext({ viewport: { width: 1366, height: 768 } })
  const requests = []
  await context.route('**/*', async route => {
    const url = new URL(route.request().url())
    if (url.origin === new URL(baseURL).origin) return route.continue()
    if (url.origin !== apiURL) return route.abort()
    requests.push(route.request())
    assert.equal(url.pathname, '/support/tickets', 'Customer page must never request agent data or AI')
    return handler(route)
  })
  const page = await context.newPage()
  await page.goto(`${baseURL}/support`)
  return { page, context, requests }
}
async function fill(page) {
  await page.getByLabel('姓名', { exact: true }).fill('展示客戶')
  await page.getByLabel('Email', { exact: true }).fill('demo.customer@example.com')
  await page.locator('#support-subject').fill('合成網站問題')
  await page.locator('#support-description').fill('退款核准後第8個工作天，請問一般處理時間？')
  await page.locator('#support-code').fill('synthetic-support-code-only')
}
test('support is outside agent login and required / email validation sends nothing', async () => {
  const { page, context, requests } = await fixture()
  try {
    await expect(page.getByRole('heading', { name: '送出客服問題' })).toBeVisible()
    await expect(page.getByRole('heading', { name: '客服 Copilot 展示環境' })).toHaveCount(0)
    await page.getByRole('button', { name: '送出問題', exact: true }).click()
    await fill(page)
    await page.getByLabel('Email', { exact: true }).fill('invalid-email')
    await page.getByRole('button', { name: '送出問題', exact: true }).click()
    assert.equal(requests.length, 0)
    await page.getByLabel('Email', { exact: true }).fill('demo.customer@example.com')
    await page.locator('#support-subject').fill('   ')
    await page.getByRole('button', { name: '送出問題', exact: true }).click()
    await expect(page.getByRole('alert')).toContainText('不能只輸入空白')
    assert.equal(requests.length, 0)
  } finally { await context.close() }
})
test('pending lock prevents duplicate requests and success requires a real-shaped receipt', async () => {
  let release
  const { page, context, requests } = await fixture(async route => {
    await new Promise(resolve => { release = resolve })
    await route.fulfill({ status: 201, json: { ticket_number: 'TK-0201' } })
  })
  try {
    await fill(page)
    await page.getByRole('button', { name: '送出問題', exact: true }).click()
    await expect(page.getByRole('button', { name: '正在送出…' })).toBeDisabled()
    await page.locator('form').evaluate(form => {
      form.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }))
    })
    assert.equal(requests.length, 1)
    assert.equal(requests[0].headers().authorization, undefined)
    assert.equal(requests[0].headers()['x-support-code'], 'synthetic-support-code-only')
    assert.deepEqual(Object.keys(requests[0].postDataJSON()).sort(), ['customer_email','customer_name','description','subject'])
    release()
    await expect(page.getByRole('status')).toContainText('TK-0201')
    await expect(page.getByRole('button', { name: '送出問題', exact: true })).toHaveCount(0)
  } finally { release?.(); await context.close() }
})
test('network failure preserves content and locks unknown-outcome resubmission', async () => {
  const { page, context, requests } = await fixture(route => route.abort('failed'))
  try {
    await fill(page)
    await page.getByRole('button', { name: '送出問題', exact: true }).click()
    await expect(page.getByRole('alert')).toContainText('無法確認問題是否已送出')
    await expect(page.locator('#support-description')).toHaveValue('退款核准後第8個工作天，請問一般處理時間？')
    await expect(page.getByRole('button', { name: '送出問題', exact: true })).toBeDisabled()
    assert.equal(requests.length, 1)
  } finally { await context.close() }
})

test('receipt uses backend subject; another question resets fields without another request or stored credential', async () => {
  const { page, context, requests } = await fixture(route => route.fulfill({status:201,
    json:{ticket_number:'TK-0201',subject:'後端已保存的問題主旨'}}))
  try {
    await fill(page)
    await page.getByRole('button',{name:'送出問題',exact:true}).click()
    await expect(page.getByRole('status')).toContainText('後端已保存的問題主旨')
    await page.getByRole('button',{name:'提出另一個問題',exact:true}).click()
    for (const selector of ['#support-name','#support-email','#support-subject','#support-description']) {
      await expect(page.locator(selector)).toHaveValue('')
    }
    await expect(page.locator('#support-code')).toHaveAttribute('type','password')
    await expect(page.locator('#support-code')).toHaveValue('synthetic-support-code-only')
    assert.equal(requests.length,1)
    assert.equal(await page.evaluate(() => JSON.stringify({...localStorage,...sessionStorage}).includes('synthetic-support-code-only')),false)
  } finally { await context.close() }
})
test('wrong access code shows safe error and allows explicit correction', async () => {
  const { page, context, requests } = await fixture(route => route.fulfill({ status: 401, json: { detail: 'private internals not displayed' } }))
  try {
    await fill(page)
    await page.getByRole('button', { name: '送出問題', exact: true }).click()
    await expect(page.getByRole('alert')).toContainText('展示提交碼不正確')
    await expect(page.getByRole('button', { name: '送出問題', exact: true })).toBeEnabled()
    assert.equal(requests.length, 1)
    await expect(page.getByText('private internals not displayed')).toHaveCount(0)
  } finally { await context.close() }
})
test('malformed success response cannot fabricate a successful ticket', async () => {
  const { page, context } = await fixture(route => route.fulfill({ status: 201, json: {} }))
  try {
    await fill(page)
    await page.getByRole('button', { name: '送出問題', exact: true }).click()
    await expect(page.getByRole('alert')).toContainText('無法確認')
    await expect(page.getByRole('heading', { name: '問題已成功送出' })).toHaveCount(0)
  } finally { await context.close() }
})
test('desktop and mobile layouts remain usable with no horizontal overflow', async () => {
  const { page, context } = await fixture()
  try {
    await mkdir('artifacts/support-form', { recursive: true })
    for (const width of [1366, 375]) {
      await page.setViewportSize({ width, height: 768 })
      await page.getByRole('button', { name: '送出問題', exact: true }).scrollIntoViewIfNeeded()
      await expect(page.getByRole('button', { name: '送出問題', exact: true })).toBeInViewport()
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true)
      await page.screenshot({ path: `artifacts/support-form/support-${width}.png`, fullPage: true })
    }
  } finally { await context.close() }
})
