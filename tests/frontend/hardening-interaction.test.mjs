// Runs the actual App in an installed browser, with every API request intercepted.
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { chromium, expect } from '@playwright/test'
import { createServer } from 'vite'
import { mkdir, readFile } from 'node:fs/promises'
import path from 'node:path'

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
  // Wait for actual module readiness, not merely a listening port.
  await server.transformRequest('/src/main.tsx')
  await server.waitForRequestsIdle()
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

test('document citation keyboard activation focuses the bound source without replacing human edits', async () => {
  const { context, page } = await fixture()
  try {
    await context.route(`${apiURL}/tickets`, route => route.fulfill({ json: [{ ...tickets[0],
      ai_suggested_reply: '如核准才退款。', document_context: { mode: 'document', generation_id: 'fake-generation',
        retrieval_run_id: 'fake-run', internal_reply: '如核准才退款。[S1]', sources: [{ id: 'fake-chunk',
          title: '合成退款政策', category: 'Refund', content: '如核准才退款。', source_label: 'S1',
          document_version: '2.0.0', section_title: '退款前提', page_start: 1, page_end: 2, source_type: 'policy' }] } }] }))
    await page.reload()
    await expect(page.locator('#agent-reply')).toHaveValue('如核准才退款。')
    await expect(page.locator('.ticket-workflow')).toContainText('知識已檢索')
    await expect(page.locator('.ticket-workflow')).toContainText('草稿已產生')
    await expect(page.locator('.ticket-workflow')).toContainText('待人工核對')
    await expect(page.locator('.pipeline-notice')).toHaveCount(0)
    await expect(page.locator('.analysis-disclosure')).toHaveCount(0)
    await expect(page.locator('.sources-disclosure')).not.toHaveAttribute('open')
    const sourceToggle = page.locator('.sources-disclosure > summary')
    await sourceToggle.focus()
    await page.keyboard.press('Enter')
    await expect(page.locator('.sources-disclosure')).toHaveAttribute('open', '')
    const sourceContent = page.locator('#source-S1 details')
    await expect(sourceContent).not.toHaveAttribute('open')
    await page.locator('#source-S1 summary').focus()
    await page.keyboard.press('Space')
    await expect(sourceContent).toHaveAttribute('open', '')
    await sourceToggle.focus()
    await page.keyboard.press('Space')
    await expect(page.locator('.sources-disclosure')).not.toHaveAttribute('open')
    await page.locator('.work-scroll').evaluate(element => { element.scrollTop = 0 })
    if (process.env.UI_CAPTURE_DIR) {
      await mkdir(process.env.UI_CAPTURE_DIR, { recursive: true })
      await page.setViewportSize({ width: 1366, height: 768 })
      await page.screenshot({ path: path.join(process.env.UI_CAPTURE_DIR, 'workspace-1366.png') })
    }
    await page.locator('#agent-reply').fill('客服人工回覆，仍待核對。')
    await page.getByText('查看 AI 原始草稿與內部來源引用（不寄送此版本）', { exact: true }).click()
    const citation = page.getByRole('button', { name: '查閱來源 [S1]', exact: true })
    await citation.focus()
    await page.keyboard.press('Enter')
    await expect(page.locator('#source-S1')).toBeFocused()
    await expect(page.locator('.sources-disclosure')).toHaveAttribute('open', '')
    await expect(sourceContent).toHaveAttribute('open', '')
    await expect(page.locator('#agent-reply')).toHaveValue('客服人工回覆，仍待核對。')
    await citation.focus()
    await page.keyboard.press('Space')
    await expect(page.locator('#source-S1')).toBeFocused()
    for (const [width, height] of [[1366, 768], [1440, 900], [1600, 900], [1920, 1080], [800, 900], [375, 812]]) {
      await page.setViewportSize({ width, height })
      await expect(page.locator('#agent-reply')).toBeVisible()
      const layout = await page.evaluate(() => ({ width: document.documentElement.scrollWidth,
        height: document.documentElement.scrollHeight, viewportWidth: innerWidth, viewportHeight: innerHeight }))
      assert.ok(layout.width <= layout.viewportWidth + 1, `horizontal overflow at ${width}`)
      assert.ok(layout.height <= layout.viewportHeight + 1, `whole-page scroll at ${width}`)
      await page.getByRole('button', { name: '檢視回覆', exact: true }).click()
      await expect(page.locator('#agent-reply')).toBeFocused()
      await expect(page.getByRole('button', { name: '傳送回覆並結案', exact: true })).toBeInViewport()
      if (width >= 1366) {
        await sourceToggle.evaluate(element => { element.parentElement.open = false })
        await page.locator('.work-scroll').evaluate(element => { element.scrollTop = 0 })
        await expect(page.getByRole('heading', { name: '客戶問題', exact: true })).toBeInViewport()
        await expect(page.locator('#agent-reply')).toBeInViewport({ ratio: 1 })
        await expect(page.getByRole('button', { name: /參考知識：1 筆已引用/ })).toBeInViewport()
      }
      if (process.env.UI_CAPTURE_DIR) {
        await page.screenshot({ path: path.join(process.env.UI_CAPTURE_DIR, `review-${width}.png`) })
      }
    }
  } finally { await context.close() }
})

test('resolved document reply remains read-only, with sources available and no send action', async () => {
  const { context, page, sends } = await fixture()
  try {
    await context.route(`${apiURL}/tickets`, route => route.fulfill({ json: [{ ...tickets[0],
      status: 'resolved', final_response: '已保存的人工回覆', used_ai_suggestion: true, was_human_edited: true,
      email_delivery_submitted: true, email_delivery_submitted_at: '2026-10-04T00:00:00Z',
    }] }))
    await page.reload()
    await expect(page.locator('#agent-reply')).toHaveValue('已保存的人工回覆')
    await expect(page.locator('#agent-reply')).not.toBeEditable()
    await expect(page.locator('.ticket-workflow')).toContainText('已結案')
    await expect(page.getByRole('button', { name: '傳送回覆並結案', exact: true })).toHaveCount(0)
    await expect(page.getByText('Email 已提交傳送', { exact: true })).toBeVisible()
    await expect(page.getByRole('button', { name: /參考知識：尚無關聯知識/ })).toHaveCount(0)
    assert.equal(sends.length, 0)
  } finally { await context.close() }
})

test('five retrieval candidates display only three cited sources and preserve keyboard review', async () => {
  const { context, page, sends } = await fixture()
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  const customerReply = '您好，退款核准後通常需要 5–10 個工作天，退回原付款方式。\n\n請提供退款核准日期與訂單編號，以便核對目前是否仍在處理期間。實際入帳時間依金融機構作業而異，無法保證特定日期。'
  const content = Array(30).fill('若超過正常處理期間，應先確認退款日期與原付款方式；不得保證特定入帳日期。').join('\n\n')
  try {
    await context.route(`${apiURL}/tickets`, route => route.fulfill({ json: [{ ...tickets[0], channel: 'web form',
      subject: '退款核准後尚未收到款項', description: '先前退款已核准，但我還沒有看到款項。\n請問目前需要確認哪些資訊？',
      ai_suggested_reply: customerReply, document_context: { mode: 'document', generation_id: 'fixture-generation',
        retrieval_run_id: 'fixture-run', internal_reply: `${customerReply}[S1][S2][S3][S1]`,
        sources: Array.from({ length: 5 }, (_, index) => ({ id: `fixture-chunk-${index}`, source_label: `S${index + 1}`,
          title: `合成來源文件 ${index + 1}`, category: 'Refund', content, document_version: '2.0.0',
          page_start: index + 1, page_end: index + 2, section_title: '退款處理與前置條件', source_type: index ? 'sop' : 'policy' })),
      } }] }))
    await page.reload()
    await expect(page.locator('#agent-reply')).toHaveValue(customerReply)
    await expect(page.locator('.knowledge-match')).toHaveCount(3)
    await expect(page.locator('#source-S4, #source-S5')).toHaveCount(0)
    await expect(page.locator('.knowledge-full').first()).not.toBeVisible()
    await expect(page.locator('.pipeline-notice')).toHaveCount(0)
    for (const width of [1366, 1440, 800, 375]) {
      await page.setViewportSize({ width, height: width === 1366 ? 768 : 900 })
      await page.locator('.work-scroll').evaluate(element => { element.scrollTop = 0 })
      await expect(page.getByRole('heading', { name: '客戶問題', exact: true })).toBeInViewport()
      await expect(page.locator('#agent-reply')).toBeInViewport()
      if (process.env.UI_CAPTURE_DIR) await page.screenshot({ path: path.join(process.env.UI_CAPTURE_DIR, `refund-${width}.png`) })
      const shortcut = page.getByRole('button', { name: /參考知識：3 筆已引用/ })
      await shortcut.click()
      await expect(page.locator('#knowledge-sources')).toBeFocused()
      await expect(page.locator('.knowledge-match')).toHaveCount(3)
      await page.locator('#source-S2 summary').click()
      await expect(page.locator('#source-S2 .knowledge-full')).toBeVisible()
      if (process.env.UI_CAPTURE_DIR) await page.screenshot({ path: path.join(process.env.UI_CAPTURE_DIR, `sources-${width}.png`) })
      await page.locator('#source-S2 summary').click()
      await page.locator('.sources-disclosure > summary').click()
      await expect(page.locator('.sources-disclosure')).not.toHaveAttribute('open')
      await page.getByRole('button', { name: '檢視回覆', exact: true }).click()
      await expect(page.locator('#agent-reply')).toHaveValue(customerReply)
      if (width <= 800) {
        await page.getByRole('button', { name: /選擇工單/ }).click()
        await expect(page.locator('.queue-item')).toBeVisible()
        await page.getByRole('button', { name: /收合工單列表/ }).click()
        await expect(page.locator('#agent-reply')).toBeVisible()
      }
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth && document.documentElement.scrollHeight <= innerHeight))
      await expect(page.getByRole('button', { name: '確認回覆並結案', exact: true })).toBeInViewport()
    }
    await page.locator('#agent-reply').fill(`${customerReply}\n客服修改，尚未決定送出。`)
    await expect(page.getByText(/人工修改尚未送出/)).toBeVisible()
    assert.equal(sends.length, 0)
    assert.deepEqual(errors, [])
  } finally { await context.close() }
})

test('search and filters never replace the active editor; explicit switching remains guarded', async () => {
  const { context, page } = await fixture()
  try {
    await page.locator('#agent-reply').fill('客服人工修改，尚未寄出')
    await page.getByRole('textbox', { name: '搜尋工單', exact: true }).fill('帳號')
    await expect(page.locator('#agent-reply')).toHaveValue('客服人工修改，尚未寄出')
    await page.getByRole('button', { name: /^待處理/ }).click()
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

test('four-page navigation preserves the dirty editor and catalogue disclosures support keyboard/PDF', async () => {
  const { context, page, sends } = await fixture()
  try {
    await expect(page.getByText('工作階段備註', { exact: true })).toHaveCount(0)
    await page.locator('#agent-reply').fill('保留這份人工修改')
    page.once('dialog', dialog => dialog.dismiss())
    await page.getByRole('button', { name: '知識庫', exact: true }).click()
    await expect(page.locator('#agent-reply')).toHaveValue('保留這份人工修改')
    page.once('dialog', dialog => dialog.accept())
    await page.getByRole('button', { name: '知識庫', exact: true }).click()
    await expect(page.getByRole('heading', { name: '企業知識庫', exact: true })).toBeVisible()
    await expect(page.locator('.document-item')).toHaveCount(7)
    await expect(page.locator('.catalog-summary')).toContainText('12 個可檢索章節')
    const document = page.locator('.document-item').filter({ hasText: 'NovaShop 退款與取消政策' })
    const target = await document.count() ? document : page.locator('.document-item').nth(1)
    await target.locator('> summary').focus()
    await page.keyboard.press('Enter')
    await expect(target).toHaveAttribute('open', '')
    const section = target.locator('.catalog-section').first()
    await section.locator('> summary').focus()
    await page.keyboard.press('Space')
    await expect(section).toHaveAttribute('open', '')
    await expect(section).toContainText('第 1 頁')
    const pdf = target.getByRole('link', { name: /開啟來源 PDF/ })
    assert.equal((await context.request.get(new URL(await pdf.getAttribute('href'), baseURL).href)).status(), 200)
    await expect(pdf).toHaveAttribute('rel', 'noopener noreferrer')
    await page.getByRole('button', { name: '統計', exact: true }).click()
    await expect(page.getByRole('heading', { name: '案件與 Copilot 使用概況', exact: true })).toBeVisible()
    await expect(page.getByText(/尚無已結案回覆可供分析/)).toBeVisible()
    await page.getByRole('button', { name: '儀表板', exact: true }).click()
    await expect(page.getByRole('heading', { name: '客服營運總覽', exact: true })).toBeVisible()
    await expect(page.locator('.work-metrics')).toContainText('待人工核對2')
    await expect(page.getByText('高優先待處理', { exact: true })).toHaveCount(0)
    await page.locator('.work-row').filter({ hasText: '付款問題' }).click()
    await expect(page.locator('#agent-reply')).toHaveValue('保留這份人工修改')
    assert.equal(sends.length, 0)
  } finally { await context.close() }
})

test('Dashboard, Knowledge and Analytics fit all target viewports without page overflow', async () => {
  const { context, page, sends } = await fixture()
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  try {
    for (const [route, heading, ready] of [['/', '客服營運總覽', '.work-row'], ['/knowledge', '企業知識庫', '.document-item'], ['/analytics', '案件與 Copilot 使用概況', '.analytics-grid']]) {
      await page.goto(`${baseURL}${route}`)
      await expect(page.getByRole('heading', { name: heading, exact: true })).toBeVisible()
      await expect(page.locator(ready).first()).toBeVisible()
      for (const [width, height] of [[1366, 768], [1440, 900], [1600, 900], [1920, 1080], [800, 900], [375, 812]]) {
        await page.setViewportSize({ width, height })
        const size = await page.evaluate(() => ({ x: document.documentElement.scrollWidth, y: document.documentElement.scrollHeight, w: innerWidth, h: innerHeight }))
        assert.ok(size.x <= size.w + 1 && size.y <= size.h + 1, `${route} overflow at ${width}`)
        await expect(page.locator(ready).first()).toBeVisible()
        if (width === 375) {
          const menu = await page.locator('.mobile-menu').boundingBox()
          const title = await page.locator('.page-header h1').boundingBox()
          assert.ok(title.y >= menu.y + menu.height, `${route} title overlaps mobile navigation`)
        }
        if (process.env.UI_CAPTURE_DIR && [1366, 1440, 800, 375].includes(width)) {
          await mkdir(process.env.UI_CAPTURE_DIR, { recursive: true })
          await page.screenshot({ path: path.join(process.env.UI_CAPTURE_DIR, `${route === '/' ? 'dashboard' : route.slice(1)}-${width}.png`) })
        }
      }
    }
    assert.deepEqual(errors, [])
    assert.equal(sends.length, 0)
  } finally { await context.close() }
})

test('empty and unavailable API data differ; catalogue stays available without a ticket API', async () => {
  const { context, page } = await fixture()
  try {
    await context.route(`${apiURL}/tickets`, route => route.fulfill({ json: [] }))
    await page.goto(`${baseURL}/`)
    await expect(page.getByText('目前沒有等待人工處理的案件', { exact: true })).toBeVisible()
    await page.getByRole('button', { name: '統計', exact: true }).click()
    await expect(page.getByText('尚無工單可統計', { exact: true })).toBeVisible()
    await context.route(`${apiURL}/tickets`, route => route.fulfill({ status: 503, json: { detail: 'Synthetic unavailable' } }))
    await page.reload()
    await expect(page.getByRole('alert')).toContainText('目前無法取得工單資料')
    await expect(page.getByText('尚無工單可統計', { exact: true })).toHaveCount(0)
    await page.getByRole('button', { name: '知識庫', exact: true }).click()
    await expect(page.locator('.document-item')).toHaveCount(7)
  } finally { await context.close() }
})

test('catalogue load failure is visible, safely retryable, and never becomes a fake empty catalogue', async () => {
  const { context, page } = await fixture()
  try {
    await context.route('**/canonical_documents.json*', route => route.abort())
    await page.getByRole('button', { name: '知識庫', exact: true }).click()
    await expect(page.getByRole('alert')).toContainText('無法讀取知識文件')
    await expect(page.getByText('目前沒有可檢視的知識文件', { exact: true })).toHaveCount(0)
    await context.unroute('**/canonical_documents.json*')
    await page.getByRole('button', { name: '重新讀取', exact: true }).click()
    await expect(page.locator('.document-item')).toHaveCount(7)
  } finally { await context.close() }
})

test('create form matches optional identity, validates whitespace, traps focus and fits six viewports', async () => {
  const { context, page } = await fixture()
  try {
    await page.getByRole('button', { name: '建立工單', exact: true }).click()
    const dialog = page.getByRole('dialog', { name: '建立新工單' })
    await expect(page.locator('#create-name')).toBeFocused()
    for (const selector of ['#create-email', '#create-channel', '#create-subject', '#create-message']) {
      await page.keyboard.press('Tab')
      await expect(page.locator(selector)).toBeFocused()
    }
    await page.keyboard.press('Tab')
    await expect(dialog.getByRole('button', { name: '取消', exact: true })).toBeFocused()
    await page.keyboard.press('Tab')
    await expect(dialog.getByRole('button', { name: '建立並開啟', exact: true })).toBeFocused()
    await expect(page.locator('#create-name')).not.toHaveAttribute('required')
    await expect(page.locator('#create-email')).not.toHaveAttribute('required')
    await page.locator('#create-subject').fill('   ')
    await page.locator('#create-message').fill('   ')
    await dialog.getByRole('button', { name: '建立並開啟', exact: true }).click()
    await expect(dialog.getByRole('alert')).toContainText('不能只輸入空白')
    await expect(page.locator('#create-subject')).toBeFocused()
    await expect(page.locator('#create-subject')).toHaveAttribute('aria-describedby', 'create-error')
    await page.locator('#create-email').fill('invalid-email')
    assert.equal(await page.locator('#create-email').evaluate(input => input.validity.typeMismatch), true)
    await page.locator('#create-email').fill('')
    await dialog.getByRole('button', { name: '載入示範資料', exact: true }).click()
    await expect(page.locator('#create-email')).toHaveValue('demo.customer@example.com')
    for (const [width, height] of [[1366, 768], [1440, 900], [1600, 900], [1920, 1080], [800, 900], [375, 812]]) {
      await page.setViewportSize({ width, height })
      await expect(dialog.getByRole('button', { name: '建立並開啟', exact: true })).toBeInViewport({ ratio: 1 })
      const bounds = await dialog.boundingBox()
      assert.ok(bounds.x >= 0 && bounds.y >= 0 && bounds.x + bounds.width <= width && bounds.y + bounds.height <= height)
      if (process.env.UI_CAPTURE_DIR) {
        await mkdir(process.env.UI_CAPTURE_DIR, { recursive: true })
        await page.screenshot({ path: path.join(process.env.UI_CAPTURE_DIR, `create-${width}.png`) })
      }
    }
    await dialog.getByRole('button', { name: '載入示範資料', exact: true }).focus()
    await page.keyboard.press('Tab')
    await expect(dialog.getByRole('button', { name: '關閉', exact: true })).toBeFocused()
    await page.keyboard.press('Escape')
    await expect(dialog).toHaveCount(0)
  } finally { await context.close() }
})

test('create submits once and only starts AI after the saved case response, never send or resolve', async () => {
  const { context, page } = await fixture()
  const posts = []
  let finish
  try {
    await context.route(`${apiURL}/**`, async route => {
      if (route.request().method() !== 'POST') return route.fallback()
      posts.push({ path: new URL(route.request().url()).pathname, input: route.request().postDataJSON() })
      if (route.request().url().endsWith('/tickets/3/ai-workflow')) {
        return route.fulfill({ status: 503, json: { detail: 'Synthetic unavailable' } })
      }
      if (!route.request().url().endsWith('/tickets')) return route.abort()
      await new Promise(resolve => { finish = resolve })
      return route.fulfill({ status: 201, json: { ...tickets[0], id: 3, customer_name: '', customer_email: '',
        subject: '新客服案件', description: '請確認訂單狀態', channel: 'web form', ai_suggested_reply: '' } })
    })
    await page.getByRole('button', { name: '建立工單', exact: true }).click()
    await page.locator('#create-subject').fill('新客服案件')
    await page.locator('#create-message').fill('請確認訂單狀態')
    await page.getByRole('button', { name: '建立並開啟', exact: true }).click()
    await expect(page.getByRole('button', { name: '建立工單中…', exact: true })).toBeDisabled()
    await expect(page.locator('#create-message')).toBeDisabled()
    assert.equal(posts.length, 1)
    finish()
    await expect(page).toHaveURL(/\/tickets\/3$/)
    await expect(page.getByRole('dialog')).toHaveCount(0)
    await expect(page.locator('#agent-reply')).toHaveValue('')
    await expect(page.locator('.pipeline-notice')).toContainText('案件已保存')
    assert.deepEqual(posts.map(post => post.path), ['/tickets', '/tickets/3/ai-workflow'])
    assert.equal(posts[0].input.customer_email, '')
    await expect(page.getByRole('heading', { name: '新客服案件', exact: true })).toBeVisible()
  } finally { finish?.(); await context.close() }
})

test('failed create preserves inputs with associated error and supports deliberate resubmission', async () => {
  const { context, page } = await fixture()
  let calls = 0
  try {
    await context.route(`${apiURL}/tickets`, route => {
      if (route.request().method() !== 'POST') return route.fallback()
      calls++
      return route.fulfill({ status: 503, json: { detail: 'Synthetic unavailable' } })
    })
    await page.getByRole('button', { name: '建立工單', exact: true }).click()
    await page.locator('#create-subject').fill('保留案件內容')
    await page.locator('#create-message').fill('<script>alert(1)</script>')
    await page.getByRole('button', { name: '建立並開啟', exact: true }).click()
    await expect(page.getByRole('alert')).toContainText('建立工單失敗')
    await expect(page.locator('#create-message')).toHaveValue('<script>alert(1)</script>')
    await expect(page.getByRole('button', { name: '建立並開啟', exact: true })).toBeEnabled()
    assert.equal(calls, 1)
  } finally { await context.close() }
})

test('historical accepted refund replay keeps exact saved text and sources, with five-surface Chrome visual QA', async () => {
  // Browser-only replay of existing evidence, not a DB seed or new model acceptance.
  const readJson = async file => JSON.parse(await readFile(new URL(`../../${file}`, import.meta.url), 'utf8'))
  const acceptance = await readJson('backend/evaluation/document_rag_v2_controlled_acceptance_2026-10-04.json')
  const corpus = await readJson('backend/knowledge_corpus/novashop/canonical_documents.json')
  const mapping = await readJson('backend/evaluation/document_rag_v2_cases.json')
  const saved = acceptance.cases.find(item => item.case_id === 'EVAL-017')
  const sources = saved.sources.map(source => {
    const document = corpus.documents.find(item => item.title === source.title)
    const section = document.sections.find(item => item.title === source.section)
    return { id: source.chunk_id, source_label: source.label, title: source.title, document_version: source.version,
      section_title: source.section, page_start: source.pages[0], page_end: source.pages[1], source_type: document.document_type,
      category: section.category, content: section.paragraphs.map(paragraph => paragraph.text).join('\n\n') }
  })
  const replay = mapping.cases.map((item, index) => ({ ...tickets[0], id: index + 1, subject: item.subject,
    description: item.description, channel: 'web form', created_at: '2026-10-04T00:00:00Z', ai_suggested_reply: item.case_id === 'EVAL-017' ? saved.customer_reply : '',
    document_context: { mode: 'document', generation_id: item.case_id === 'EVAL-017' ? saved.draft_id : null,
      retrieval_run_id: item.case_id === 'EVAL-017' ? saved.retrieval_run_id : null,
      internal_reply: item.case_id === 'EVAL-017' ? saved.internal_reply : null, sources: item.case_id === 'EVAL-017' ? sources : [] } }))
  const refund = replay.find(item => item.ai_suggested_reply)
  const { context, page } = await fixture()
  const posts = []
  try {
    await context.route(`${apiURL}/tickets`, route => route.fulfill({ json: replay }))
    await context.route(`${apiURL}/**`, route => {
      if (route.request().method() === 'POST') { posts.push(route.request().url()); return route.abort() }
      return route.fallback()
    })
    for (const [name, route, ready] of [['dashboard', '/', '.work-row'], ['ticket', `/tickets/${refund.id}`, '#agent-reply'],
      ['knowledge', '/knowledge', '.document-item'], ['analytics', '/analytics', '.analytics-grid']]) {
      await page.goto(`${baseURL}${route}`)
      await expect(page.locator(ready).first()).toBeVisible()
      if (name === 'ticket') {
        await expect(page.locator('#agent-reply')).toHaveValue(saved.customer_reply)
        await expect(page.locator('.sources-disclosure')).not.toHaveAttribute('open')
        assert.doesNotMatch(await page.locator('#agent-reply').inputValue(), /\[S\d+\]/)
      }
      for (const [width, height] of [[1366, 768], [1440, 900], [1600, 900], [1920, 1080], [800, 900], [375, 812]]) {
        await page.setViewportSize({ width, height })
        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1))
        if (name === 'ticket') await expect(page.getByRole('button', { name: '確認回覆並結案', exact: true })).toBeInViewport()
        if (process.env.UI_CAPTURE_DIR) {
          await mkdir(process.env.UI_CAPTURE_DIR, { recursive: true })
          await page.screenshot({ path: path.join(process.env.UI_CAPTURE_DIR, `replay-${name}-${width}.png`) })
        }
      }
      if (name === 'ticket') {
        await page.setViewportSize({ width: 1366, height: 768 })
        await page.getByRole('button', { name: /參考知識：\d+ 筆已引用/ }).click()
        await page.locator('#source-S2 summary').click()
        await expect(page.locator('#source-S2')).toContainText('NovaShop 退款政策')
        await page.getByRole('button', { name: '檢視回覆', exact: true }).click()
        await expect(page.locator('#agent-reply')).toBeFocused()
        await page.locator('#agent-reply').fill(`${saved.customer_reply}\n客服人工補充，尚未保存。`)
        await expect(page.getByText(/人工修改尚未送出/)).toBeVisible()
        page.once('dialog', dialog => dialog.accept())
      }
    }
    assert.equal(posts.length, 0)
  } finally { await context.close() }
})
