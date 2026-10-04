// Runs the actual App in an installed browser, with every API request intercepted.
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { chromium, expect } from '@playwright/test'
import { createServer } from 'vite'

let server, browser, baseURL
const apiURL = 'http://127.0.0.1:19876'
const tickets = [1, 2].map(id => ({
  id, customer_name: `Synthetic ${id}`, customer_email: `customer${id}@example.com`,
  subject: id === 1 ? '付款問題' : '帳號問題', description: '合成客戶原文', channel: 'email',
  created_at: `2026-10-0${3 - id}T00:00:00Z`, category: 'Other', priority: id === 1 ? 'medium' : 'high',
  status: 'open', ai_summary: '', ai_suggested_reply: 'AI 原始草稿', final_response: '',
  used_ai_suggestion: false, was_human_edited: false, email_delivery_submitted: false,
  email_delivery_submitted_at: null,
}))
before(async () => {
  process.env.VITE_API_BASE_URL = apiURL
  server = await createServer({ server: { host: '127.0.0.1', port: 0 } })
  await server.listen()
  baseURL = `http://127.0.0.1:${server.httpServer.address().port}`
  browser = await chromium.launch({ channel: 'chrome', headless: true })
})
after(async () => { await browser?.close(); await server?.close() })

async function fixture(sendResult) {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } })
  const sends = []
  await context.route('**/*', async route => {
    const request = route.request()
    const url = new URL(request.url())
    if (url.origin === new URL(baseURL).origin) return route.continue()
    if (url.origin !== apiURL) return route.abort()
    if (url.pathname.endsWith('/email/send-and-resolve')) {
      sends.push(request.postDataJSON())
      return route.fulfill(sendResult || { status: 503, json: { detail: { code: 'email_submission_uncertain', message: 'Manual verification required' } } })
    }
    if (url.pathname === '/tickets') return route.fulfill({ json: tickets })
    if (url.pathname.endsWith('/knowledge')) return route.fulfill({ json: [] })
    return route.abort()
  })
  const page = await context.newPage()
  await page.goto(`${baseURL}/tickets`)
  await expect(page.locator('#agent-reply')).toHaveValue('AI 原始草稿')
  return { context, page, sends }
}

test('search and filters never replace the active editor; explicit switching remains guarded', async () => {
  const { context, page } = await fixture()
  try {
    await page.locator('#agent-reply').fill('客服人工修改，尚未寄出')
    await page.getByRole('textbox', { name: '搜尋工單', exact: true }).fill('帳號')
    await expect(page.locator('#agent-reply')).toHaveValue('客服人工修改，尚未寄出')
    await page.getByRole('button', { name: /^高優先/ }).click()
    await expect(page.locator('#agent-reply')).toHaveValue('客服人工修改，尚未寄出')
    await page.getByRole('textbox', { name: '搜尋工單', exact: true }).fill('no-result')
    await expect(page.getByText('沒有符合的工單', { exact: true })).toBeVisible()
    await expect(page.locator('#agent-reply')).toHaveValue('客服人工修改，尚未寄出')
    await page.getByRole('textbox', { name: '搜尋工單', exact: true }).fill('帳號')
    page.once('dialog', dialog => dialog.dismiss())
    await page.locator('.queue-item').click()
    await expect(page.locator('#agent-reply')).toHaveValue('客服人工修改，尚未寄出')
    assert.equal(new URL(page.url()).pathname, '/tickets')
    page.once('dialog', dialog => dialog.accept())
    await page.locator('.queue-item').click()
    await expect(page).toHaveURL(/\/tickets\/2$/)
    await page.getByRole('textbox', { name: '搜尋工單', exact: true }).fill('')
    await page.getByRole('button', { name: /^全部/ }).click()
    await page.locator('.queue-item').filter({ hasText: '付款問題' }).click()
    await expect(page.locator('#agent-reply')).toHaveValue('客服人工修改，尚未寄出')
  } finally { await context.close() }
})

test('uncertain SMTP pauses resend, preserves edits, and never automatically retries', async () => {
  const { context, page, sends } = await fixture()
  try {
    await page.locator('#agent-reply').fill('Edited AI response')
    await page.getByRole('button', { name: '傳送回覆並結案', exact: true }).click()
    await expect(page.getByRole('button', { name: '傳送回覆並結案', exact: true })).toBeDisabled()
    await expect(page.getByText('寄送結果待人工確認，已暫停重寄。', { exact: false })).toBeVisible()
    await page.locator('#agent-reply').fill('Still preserved')
    await expect(page.getByRole('button', { name: '傳送回覆並結案', exact: true })).toBeDisabled()
    assert.equal(sends.length, 1)
    assert.equal(sends[0].response_origin, 'ai_edited')
    page.once('dialog', dialog => dialog.dismiss())
    await page.getByRole('button', { name: '已人工確認未寄出，解除暫停', exact: true }).click()
    await expect(page.getByRole('button', { name: '傳送回覆並結案', exact: true })).toBeDisabled()
    assert.equal(sends.length, 1)
  } finally { await context.close() }
})

test('explicit rejection stays distinct from an uncertain outcome', async () => {
  const { context, page, sends } = await fixture({ status: 503, json: { detail: { code: 'email_not_submitted', outcome: 'rejected' } } })
  try {
    await page.locator('#agent-reply').fill('Pure manual response')
    await page.getByRole('button', { name: '此回覆為純人工撰寫（保留文字）', exact: true }).click()
    await expect(page.locator('#agent-reply')).toHaveValue('Pure manual response')
    await expect(page.getByText('草稿來源：客服人工撰寫', { exact: true })).toBeVisible()
    await page.getByRole('button', { name: '傳送回覆並結案', exact: true }).click()
    await expect(page.getByText(/本次操作未提交郵件或被明確拒絕/)).toBeVisible()
    await expect(page.getByRole('button', { name: '傳送回覆並結案', exact: true })).toBeEnabled()
    assert.equal(sends.length, 1)
    assert.equal(sends[0].response_origin, 'manual')
  } finally { await context.close() }
})
