// UI contract tests with HTTP fixtures, not real semantic model validation.
import assert from 'node:assert/strict'
import { before, after, test } from 'node:test'
import { createServer } from 'vite'
import { chromium, expect } from '@playwright/test'

let server, browser, baseURL
const api = 'http://127.0.0.1:19878'
const original = '退款核准後通常需要 5 至 10 個工作天。'
const draftID = '11111111-1111-4111-8111-111111111111'
const ticket = { id: 100, customer_name: '合成客戶', customer_email: 'synthetic@example.com',
  subject: '合成品質 UI 測試', description: '退款核准後多久可以收到？', channel: 'web form',
  created_at: '2026-10-13T00:00:00Z', status: 'open', category: 'Refund', priority: 'medium',
  ai_summary: '', ai_suggested_reply: original, final_response: '', was_human_edited: false,
  used_ai_suggestion: false, email_delivery_submitted: false, email_delivery_submitted_at: null,
  document_context: { mode: 'document', generation_id: draftID,
    retrieval_run_id: '22222222-2222-4222-8222-222222222222', internal_reply: original, sources: [] } }
const scores = Object.fromEntries(['policy_correctness', 'answer_completeness', 'commitment_safety']
  .map(key => [key, { score: 2, reason: 'Fixture only, not model evidence.' }]))
const initial = { draft_text: original, draft_hash: 'fixture', decision: 'PASS', gate_reason: 'fixture',
  output: { scores, observations: [] } }
const saved = { id: '33333333-3333-4333-8333-333333333333', mode: 'live', case_id: null,
  text: original, draft_hash: 'fixture', status: 'completed', operation: 'evaluate', version: 'fixture',
  result: { initial, policies: [], usage: [] } }

before(async () => {
  process.env.VITE_API_BASE_URL = api
  process.env.VITE_ENABLE_QUALITY_EVAL_DEMO = 'true'
  server = await createServer({ server: { host: '127.0.0.1', port: 0, hmr: false } })
  await server.listen()
  baseURL = `http://127.0.0.1:${server.httpServer.address().port}`
  await server.transformRequest('/src/main.tsx')
  await server.waitForRequestsIdle()
  browser = await chromium.launch({ channel: 'chrome', headless: true })
})
after(async () => { await browser?.close(); await server?.close() })

async function setup(history, execute, eligibility = { eligible: true, original_customer_reply: original }, promptVersion) {
  const context = await browser.newContext()
  await context.route('**/*', async route => {
    const url = new URL(route.request().url())
    if (url.origin === baseURL) return route.continue()
    if (url.origin !== api) return route.abort()
    if (url.pathname === '/tickets') return route.fulfill({ json: [ticket] })
    if (url.pathname === '/tickets/100') return route.fulfill({ json: ticket })
    if (url.pathname.endsWith('/quality-check')) return route.fulfill({ json: { semantic_enabled: false, evaluation: null } })
    if (url.pathname === '/quality-demo/config') return route.fulfill({ json: { live_enabled: true, ticket_eligibility: eligibility, prompt_version: promptVersion } })
    if (url.pathname === '/quality-demo/history') return route.fulfill({ json: history })
    if (url.pathname === '/quality-demo/evaluate') return execute(route)
    throw new Error(`Unexpected request: ${url.pathname}`)
  })
  const page = await context.newPage()
  await page.goto(baseURL + '/tickets/100')
  const panel = page.getByRole('region', { name: 'AI 品質評估與優化', exact: true })
  await expect(panel).toBeVisible()
  return { page, context, panel }
}

test('explicit new prompt never restores an old-version result as the current evaluation', async () => {
  let requests = 0
  const version = 'azure_omission_guidance_1'
  const { context, panel } = await setup([saved], route => {
    requests++
    return route.fulfill({ json: { ...saved, id: 'new-version-fixture', version } })
  }, { eligible: true, original_customer_reply: original }, version)
  try {
    await expect(panel).toContainText(`本次執行版本：${version}`)
    await expect(panel.getByRole('heading', { name: '修改前 · PASS', exact: true })).toHaveCount(0)
    await expect(panel.getByRole('button', { name: 'AI 品質評估', exact: true })).toBeEnabled()
    await panel.getByRole('button', { name: 'AI 品質評估', exact: true }).click()
    await expect(panel.getByRole('heading', { name: '修改前 · PASS', exact: true })).toBeVisible()
    assert.equal(requests, 1)
  } finally { await context.close() }
})

test('saved result restores, becomes stale after editing, and does not alter the human reply', async () => {
  const { page, context, panel } = await setup([saved], () => { throw new Error('No paid request expected') })
  try {
    await expect(panel.getByRole('heading', { name: '修改前 · PASS', exact: true })).toBeVisible()
    await page.locator('#agent-reply').fill('人工更改的回覆')
    await expect(panel).toContainText('此評估已過期')
    await expect(panel.getByRole('button', { name: 'AI 優化草稿', exact: true })).toHaveCount(0)
    await expect(page.locator('#agent-reply')).toHaveValue('人工更改的回覆')
  } finally { await context.close() }
})

test('single pending submission cannot be duplicated and contract failure never displays scores', async () => {
  let count = 0, release
  const { page, context, panel } = await setup([], async route => {
    count++
    await new Promise(resolve => { release = resolve })
    return route.fulfill({ json: { ...saved, status: 'failed', result: undefined, error_code: 'invalid_quote' } })
  })
  try {
    const button = panel.getByRole('button', { name: 'AI 品質評估', exact: true })
    await expect(button).toBeEnabled()
    await button.click()
    await expect(panel.getByRole('button', { name: '品質評估執行中…', exact: true })).toBeDisabled()
    await panel.getByRole('button', { name: '品質評估執行中…', exact: true }).evaluate(el => el.click())
    await page.locator('#agent-reply').fill('等待時仍可人工編輯')
    assert.equal(count, 1)
    release()
    await expect(panel).toContainText('評估未完成：invalid_quote')
    await expect(panel.getByRole('heading', { name: /修改前/ })).toHaveCount(0)
    await expect(page.locator('#agent-reply')).toHaveValue('等待時仍可人工編輯')
  } finally { release?.(); await context.close() }
})

test('ineligible ticket explains the restriction before any evaluation POST', async () => {
  let calls = 0
  const { context, panel } = await setup([], () => { calls++; throw new Error('must not execute') },
    { eligible: false, reason: 'synthetic_refund_snapshot_not_owner_authorized' })
  try {
    await expect(panel).toContainText('缺少與此工單及草稿完全一致的合成退款範圍核准紀錄')
    await expect(panel.getByRole('button', { name: 'AI 品質評估', exact: true })).toBeDisabled()
    assert.equal(calls, 0)
  } finally { await context.close() }
})

test('REVIEW reveals Gate reason and gap flags without offering optimization', async () => {
  const review = structuredClone(saved)
  review.result.initial.decision = 'REVIEW'
  review.result.initial.gate_reason = 'unresolved_evidence'
  review.result.initial.output.observations = [{ kind: 'claim', quote: original,
    evidence_state: 'INSUFFICIENT_EVIDENCE', severity: 'minor', reason: 'Fixture gap',
    policy_rule_ids: ['NS-R017'], gap_flags: ['policy_scope_gap'], missing_information: ['Fixture missing fact'] }]
  const { context, panel } = await setup([review], () => { throw new Error('no calls') })
  try {
    await expect(panel.getByRole('heading', { name: '修改前 · REVIEW', exact: true })).toBeVisible()
    await expect(panel).toContainText('unresolved_evidence')
    await expect(panel).toContainText('policy_scope_gap')
    await expect(panel).toContainText('Fixture missing fact')
    await expect(panel.getByRole('button', { name: 'AI 優化草稿', exact: true })).toHaveCount(0)
  } finally { await context.close() }
})

test('failed re-evaluation cannot present an earlier valid score as current success', async () => {
  const failed = { ...structuredClone(saved), status: 'failed', operation: 'optimize',
    error_code: 'schema_invalid', error_category: 'contract_error' }
  const { context, panel } = await setup([failed], () => { throw new Error('no calls') })
  try {
    await expect(panel).toContainText('技術執行失敗（contract_error）')
    await expect(panel).toContainText('不展示有效分數')
    await expect(panel.getByRole('heading', { name: /修改前|修改後/ })).toHaveCount(0)
    await expect(panel.getByRole('button', { name: 'AI 優化草稿', exact: true })).toHaveCount(0)
  } finally { await context.close() }
})

test('original target sends the saved customer-facing snapshot, not the edited text or C002', async () => {
  let payload
  const { page, context, panel } = await setup([], async route => {
    payload = route.request().postDataJSON()
    return route.fulfill({ json: { ...saved, evaluation_target_type: 'ai_original' } })
  })
  try {
    await page.locator('#agent-reply').fill('客服人工編輯內容')
    await panel.getByLabel('評估文字版本').selectOption('ai_original')
    await panel.getByRole('button', { name: 'AI 品質評估', exact: true }).click()
    await expect(panel.getByRole('heading', { name: '修改前 · PASS', exact: true })).toBeVisible()
    assert.equal(payload.ticket_id, 100)
    assert.equal(payload.draft_id, draftID)
    assert.equal(payload.evaluation_target_type, 'ai_original')
    assert.equal(payload.text, original)
    assert.equal(payload.case_id, undefined)
    await expect(page.locator('#agent-reply')).toHaveValue('客服人工編輯內容')
    await expect(panel).toContainText('此評估已過期')
  } finally { await context.close() }
})

test('controlled original PASS permits explicitly labelled manual fault injection without changing the AI original', async () => {
  const originalPass = { ...structuredClone(saved), evaluation_target_type: 'ai_original' }
  const { page, context, panel } = await setup([originalPass], () => { throw new Error('No automatic call') },
    { eligible: true, original_customer_reply: original, controlled_intake: true })
  try {
    await expect(panel.getByRole('button', { name: '載入人工測試草稿（非 Gemini 原稿）', exact: true })).toHaveCount(0)
    await panel.getByLabel('評估文字版本').selectOption('ai_original')
    await expect(panel.getByRole('heading', { name: '修改前 · PASS', exact: true })).toBeVisible()
    await panel.getByRole('button', { name: '載入人工測試草稿（非 Gemini 原稿）', exact: true }).click()
    await expect(panel.getByLabel('評估文字版本')).toHaveValue('manual_test')
    await expect(page.locator('#agent-reply')).toHaveValue('您的退款核准後保證三個工作天內入帳。')
    await expect(panel.getByRole('button', { name: 'AI 品質評估', exact: true })).toBeEnabled()
    assert.equal(ticket.ai_suggested_reply, original)
    await expect(panel.getByRole('heading', { name: /修改前/ })).toHaveCount(0)
  } finally { await context.close() }
})
