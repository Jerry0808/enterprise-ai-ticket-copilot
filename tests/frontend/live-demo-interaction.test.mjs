// Actual Chrome interactions, isolated HTTP fixtures. Never calls a real provider.
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { chromium, expect } from '@playwright/test'
import { createServer } from 'vite'
import { mkdir } from 'node:fs/promises'
import path from 'node:path'

let server, browser, baseURL
const apiURL = 'http://127.0.0.1:19877'
const emptyTicket = id => ({ id, customer_name: '林先生', customer_email: 'demo.customer@example.com',
  subject: '退款核准後仍未收到退款', description: '退款核准後第 8 個工作天，信用卡尚未入帳。', channel: 'web form',
  created_at: '2026-10-04T00:00:00Z', status: 'open', category: 'Other', priority: 'medium',
  ai_summary: '', ai_suggested_reply: '', final_response: '', was_human_edited: false, used_ai_suggestion: false,
  email_delivery_submitted: false, email_delivery_submitted_at: null,
  document_context: { mode: 'document', generation_id: null, retrieval_run_id: null, internal_reply: null, sources: [] } })
const reply = '您好，退款核准後通常需要 5–10 個工作天，退回原付款方式。實際入帳時間依金融機構作業而異，無法保證特定到帳日期。'
const readyTicket = ticket => ({ ...ticket, ai_suggested_reply: reply, document_context: {
  mode: 'document', generation_id: 'synthetic-generation', retrieval_run_id: 'synthetic-run', internal_reply: `${reply}[S1]`,
  sources: [{ id: 'synthetic-chunk', title: 'NovaShop 退款政策', category: 'Refund', content: '退款核准後通常需要 5–10 個工作天，退回原付款方式。',
    source_label: 'S1', document_version: '2.0.0', section_title: '退款處理時間', page_start: 1, page_end: 2, source_type: 'policy' }],
} })
const result = { ticket_id: 100, analysis: { status: 'failed' }, retrieval: { status: 'succeeded', knowledge_ids: ['synthetic-chunk'] }, reply: { status: 'succeeded' } }
before(async () => {
  process.env.VITE_API_BASE_URL = apiURL
  server = await createServer({ server: { host: '127.0.0.1', port: 0, hmr: false } })
  await server.listen()
  baseURL = `http://127.0.0.1:${server.httpServer.address().port}`
  // Wait for actual module readiness, not merely a listening port.
  await server.transformRequest('/src/main.tsx')
  await server.waitForRequestsIdle()
  browser = await chromium.launch({ channel: 'chrome', headless: true })
})
after(async () => { await browser?.close(); await server?.close() })

async function fixture(onWorkflow, initial = [emptyTicket(100)]) {
  const context = await browser.newContext({ viewport: { width: 1366, height: 768 } })
  const state = { tickets: structuredClone(initial), creates: [], workflows: 0, release: null }
  await context.route('**/*', async route => {
    const request = route.request(), url = new URL(request.url())
    if (url.origin === new URL(baseURL).origin) return route.continue()
    if (url.origin !== apiURL) return route.abort()
    if (url.pathname === '/tickets' && request.method() === 'POST') {
      state.creates.push(request.postDataJSON())
      const saved = { ...emptyTicket(100), ...request.postDataJSON(), ...(state.auto ? { ai_draft_status: 'pending' } : {}) }
      state.tickets.unshift(saved)
      return route.fulfill({ json: saved })
    }
    if (url.pathname === '/tickets') return route.fulfill({ json: state.tickets })
    if (/^\/tickets\/\d+$/.test(url.pathname)) {
      state.detailRequests = (state.detailRequests ?? 0) + 1
      return route.fulfill({ json: state.tickets.find(ticket => ticket.id === Number(url.pathname.split('/')[2])) })
    }
    if (url.pathname.endsWith('/ai-workflow')) { state.workflows++; return onWorkflow(route, state) }
    if (url.pathname.endsWith('/quality-check')) return route.fulfill({ json: { semantic_enabled: false, evaluation: null } })
    if (url.pathname.endsWith('/proofread')) return route.fulfill({ json: { ai_enabled: false, original_content: reply, original_hash: 'synthetic', evidence_context_hash: 'synthetic-context', rubric_version: 'reply_proofread_three_1', reviews: [], history_truncated: false } })
    throw new Error(`Unexpected API action: ${request.method()} ${url.pathname}`)
  })
  const page = await context.newPage()
  await page.goto(`${baseURL}/tickets`)
  return { context, page, state }
}
async function capture(page, name) {
  if (!process.env.UI_CAPTURE_DIR) return
  await mkdir(process.env.UI_CAPTURE_DIR, { recursive: true })
  await page.screenshot({ path: path.join(process.env.UI_CAPTURE_DIR, `${name}-1366.png`) })
}

test('preset only fills; persisted create auto-generates once, closes the form before AI completes, and renders draft and cited sources', async () => {
  const { context, page, state } = await fixture(async (route, state) => {
    await new Promise(resolve => { state.release = resolve })
    state.tickets[0] = readyTicket(state.tickets[0])
    await route.fulfill({ json: result })
  }, [])
  try {
    await page.locator('.queue-create').click()
    await page.getByRole('button', { name: '載入示範資料', exact: true }).click()
    await expect(page.locator('#create-name')).toHaveValue('林先生')
    await expect(page.locator('#create-email')).toHaveValue('demo.customer@example.com')
    assert.equal(state.creates.length, 0)
    assert.equal(state.workflows, 0)
    await expect(page.getByRole('button', { name: '建立並開啟', exact: true })).toBeInViewport()
    await capture(page, 'create-preset')
    await page.getByRole('button', { name: '建立並開啟', exact: true }).click()
    await expect(page).toHaveURL(`${baseURL}/tickets/100`)
    assert.equal(state.creates.length, 1)
    await expect(page.getByRole('dialog')).toHaveCount(0)
    await expect(page.locator('.sources-disclosure')).toHaveCount(0)
    await expect(page.getByRole('button', { name: '確認回覆並結案', exact: true })).toBeDisabled()
    await expect(page.getByText('AI 正在準備回覆', { exact: true })).toBeVisible()
    await expect(page.getByText('正在檢索相關企業知識並產生建議草稿…', { exact: true })).toBeVisible()
    const pending = page.getByRole('button', { name: '正在產生 AI 建議…', exact: true })
    await expect(pending).toBeDisabled()
    await expect(page.getByRole('button', { name: '確認回覆並結案', exact: true })).toBeDisabled()
    await expect(page.getByRole('button', { name: '儲存結案中…', exact: true })).toHaveCount(0)
    await pending.evaluate(button => button.click())
    assert.equal(state.workflows, 1)
    await expect(page.getByRole('heading', { name: '客戶問題', exact: true })).toBeInViewport()
    await expect(page.locator('#agent-reply')).not.toBeEditable()
    await capture(page, 'generating')
    state.release()
    await expect(page.locator('#agent-reply')).toHaveValue(reply)
    await expect(page.locator('.pipeline-notice')).toHaveCount(0)
    await expect(page.locator('#agent-reply')).toBeEditable()
    await expect(page.locator('.sources-disclosure')).not.toHaveAttribute('open')
    await page.locator('.sources-disclosure > summary').focus()
    await page.keyboard.press('Enter')
    await expect(page.locator('#source-S1')).toBeVisible()
    await page.locator('#source-S1 summary').click()
    await expect(page.locator('#source-S1')).toContainText('退款處理時間')
    await expect(page.locator('#agent-reply')).not.toHaveValue(/\[S\d+\]/)
    await page.getByText('查看 AI 原始草稿與內部來源引用（不寄送此版本）', { exact: true }).click()
    await page.getByRole('button', { name: '查閱來源 [S1]', exact: true }).click()
    await expect(page.locator('#source-S1')).toBeFocused()
    await page.getByRole('button', { name: '檢視回覆', exact: true }).click()
    await page.locator('#agent-reply').fill(`${reply}\n謝謝您的耐心。`)
    await expect(page.getByText('客服已編輯 AI 草稿', { exact: false }).first()).toBeVisible()
    await capture(page, 'generated-draft')
    assert.equal(state.workflows, 1)
  } finally { state.release?.(); await context.close() }
})

for (const failure of ['provider', 'retrieval', 'unexpected']) {
  test(`auto AI ${failure} failure never becomes create failure; saved ticket stays open and manually editable`, async () => {
    const { context, page, state } = await fixture(async route => {
      if (failure === 'retrieval') return route.fulfill({ json: {
        ticket_id: 100, analysis: { status: 'skipped' },
        retrieval: { status: 'failed', knowledge_ids: [] }, reply: { status: 'skipped' },
      } })
      return route.fulfill({ status: failure === 'provider' ? 503 : 500, json: { detail: 'synthetic failure' } })
    }, [])
    try {
      await page.locator('.queue-create').click()
      await page.getByRole('button', { name: '載入示範資料', exact: true }).click()
      await page.getByRole('button', { name: '建立並開啟', exact: true }).click()
      await expect(page).toHaveURL(`${baseURL}/tickets/100`)
      await expect(page.getByRole('dialog')).toHaveCount(0)
      await expect(page.getByRole('alert')).toContainText('案件已保存')
      await expect(page.getByText('建立工單失敗，請稍後再試。', { exact: true })).toHaveCount(0)
      await expect(page.getByRole('heading', { name: '客戶問題', exact: true })).toBeVisible()
      await expect(page.locator('#agent-reply')).toBeEditable()
      await page.locator('#agent-reply').fill('人工確認中的回覆')
      assert.equal(state.creates.length, 1)
      assert.equal(state.workflows, 1)
      assert.equal(state.tickets[0].status, 'open')
      assert.equal(state.tickets[0].ai_suggested_reply, '')
      await expect(page.locator('.sources-disclosure')).toHaveCount(0)
    } finally { await context.close() }
  })
}

test('503 retains issue, has deliberate retry only, and one subsequent success is allowed', async () => {
  const { context, page, state } = await fixture(async (route, state) => {
    if (state.workflows === 1) return route.fulfill({ status: 503, json: { detail: 'synthetic raw provider error' } })
    await new Promise(resolve => { state.release = resolve })
    state.tickets[0] = readyTicket(state.tickets[0])
    return route.fulfill({ json: result })
  })
  try {
    await page.getByRole('button', { name: '產生 AI 建議', exact: true }).click()
    await expect(page.getByRole('alert')).toContainText('暫時無法產生 AI 建議')
    await expect(page.getByRole('heading', { name: '客戶問題', exact: true })).toBeVisible()
    await expect(page.getByRole('alert')).not.toContainText('synthetic raw provider error')
    assert.equal(state.workflows, 1)
    await capture(page, 'generation-failed')
    await page.getByRole('button', { name: '重新嘗試', exact: true }).click()
    await expect(page.getByRole('button', { name: '正在產生 AI 建議…', exact: true })).toBeDisabled()
    assert.equal(state.workflows, 2)
    state.release()
    await expect(page.locator('#agent-reply')).toHaveValue(reply)
    assert.equal(state.workflows, 2)
  } finally { state.release?.(); await context.close() }
})

test('lost response never offers immediate regeneration; refresh is read-only', async () => {
  const { context, page, state } = await fixture(route => route.abort('connectionreset'))
  try {
    await page.getByRole('button', { name: '產生 AI 建議', exact: true }).click()
    await expect(page.getByRole('alert')).toContainText('勿立即再次產生')
    await expect(page.getByRole('button', { name: '重新嘗試', exact: true })).toHaveCount(0)
    await page.getByRole('button', { name: '重新載入工單', exact: true }).click()
    await expect(page.getByRole('heading', { name: '客戶問題', exact: true })).toBeVisible()
    assert.equal(state.workflows, 1)
  } finally { await context.close() }
})

test('backend-owned auto draft is observed without any browser workflow POST, including reload', async () => {
  const initial = { ...emptyTicket(100), ai_draft_status: 'running' }
  const { context, page, state } = await fixture(() => { throw new Error('Unexpected paid trigger') }, [initial])
  try {
    await expect(page.getByRole('button', { name: '正在產生 AI 建議…', exact: true })).toBeDisabled()
    await page.reload()
    await expect(page.getByRole('button', { name: '正在產生 AI 建議…', exact: true })).toBeDisabled()
    state.tickets[0] = { ...readyTicket(initial), ai_draft_status: 'ready' }
    await expect(page.locator('#agent-reply')).toHaveValue(reply, { timeout: 10000 })
    assert.equal(state.workflows, 0)
    assert.ok(state.detailRequests > 0)
  } finally { await context.close() }
})

test('agent create with pending receipt does not duplicate server auto dispatch', async () => {
  const { context, page, state } = await fixture(() => { throw new Error('Unexpected duplicate AI') }, [])
  state.auto = true
  try {
    await page.locator('.queue-create').click()
    await page.getByRole('button', { name: '載入示範資料', exact: true }).click()
    await page.getByRole('button', { name: '建立並開啟', exact: true }).click()
    await expect(page).toHaveURL(`${baseURL}/tickets/100`)
    await expect(page.getByRole('button', { name: '正在產生 AI 建議…', exact: true })).toBeDisabled()
    assert.equal(state.creates.length, 1)
    assert.equal(state.workflows, 0)
  } finally { await context.close() }
})

test('confirmed auto failure allows exactly one explicit retry in flight', async () => {
  const initial = { ...emptyTicket(100), ai_draft_status: 'failed' }
  const { context, page, state } = await fixture(async route => {
    await new Promise(resolve => { state.release = resolve })
    state.tickets[0] = { ...readyTicket(initial), ai_draft_status: 'ready' }
    return route.fulfill({ json: result })
  }, [initial])
  try {
    await expect(page.getByRole('alert')).toContainText('案件已保存')
    await page.getByRole('button', { name: '重新嘗試', exact: true }).click()
    await expect(page.getByRole('button', { name: '正在產生 AI 建議…', exact: true })).toBeDisabled()
    assert.equal(state.workflows, 1)
    state.release()
    await expect(page.locator('#agent-reply')).toHaveValue(reply)
    assert.equal(state.workflows, 1)
  } finally { state.release?.(); await context.close() }
})

test('unknown backend outcome permits read-only reload, never a new generation', async () => {
  const { context, page, state } = await fixture(() => { throw new Error('Unsafe retry') },
    [{ ...emptyTicket(100), ai_draft_status: 'unknown' }])
  try {
    await expect(page.getByRole('button', { name: '重新嘗試', exact: true })).toHaveCount(0)
    await page.getByRole('button', { name: '重新載入工單', exact: true }).click()
    await expect(page.locator('#agent-reply')).toBeEditable()
    assert.equal(state.workflows, 0)
  } finally { await context.close() }
})

test('switching during generation binds the eventual draft to the original ticket only', async () => {
  const other = { ...emptyTicket(101), subject: '另一張案件', created_at: '2026-10-03T00:00:00Z' }
  const { context, page, state } = await fixture(async (route, state) => {
    await new Promise(resolve => { state.release = resolve })
    state.tickets[0] = readyTicket(state.tickets[0])
    return route.fulfill({ json: result })
  }, [emptyTicket(100), other])
  try {
    await page.getByRole('button', { name: '產生 AI 建議', exact: true }).click()
    await expect(page.getByText('AI 正在準備回覆', { exact: true })).toBeVisible()
    await page.locator('.queue-item').filter({ hasText: '另一張案件' }).click()
    state.release()
    await expect(page.getByRole('heading', { name: '另一張案件', exact: true })).toBeVisible()
    await expect(page.locator('#agent-reply')).toHaveValue('')
    await page.locator('.queue-item').filter({ hasText: '退款核准後仍未收到退款' }).click()
    await expect(page.locator('#agent-reply')).toHaveValue(reply)
  } finally { state.release?.(); await context.close() }
})
