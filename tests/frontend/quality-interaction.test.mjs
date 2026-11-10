// Real Chrome, isolated synthetic API responses. No external AI or SMTP.
import assert from 'node:assert/strict'
import { before, after, test } from 'node:test'
import { chromium, expect } from '@playwright/test'
import { createServer } from 'vite'

let server, browser, baseURL
const apiURL = 'http://127.0.0.1:19879'
const draft = '請先確認必要條件，符合後才能進一步處理。'
const ticket = { id: 101, subject: '合成品質測試案件', description: '需要先確認哪些條件？', customer_name: '展示客戶', customer_email: 'demo@example.com', channel: 'email', created_at: '2026-10-08T00:00:00Z', category: 'Other', priority: 'medium', status: 'open', ai_summary: '', ai_suggested_reply: draft, final_response: '', used_ai_suggestion: false, was_human_edited: false, email_delivery_submitted: false, email_delivery_submitted_at: null, document_context: { mode: 'document', generation_id: 'synthetic-draft', retrieval_run_id: 'synthetic-run', internal_reply: `${draft}[S1]`, sources: [{ id: 'synthetic-source', title: '合成正式政策', category: 'Other', content: '符合條件後才能處理。', source_label: 'S1', document_version: '1', section_title: '條件', page_start: 1, page_end: 1, source_type: 'policy' }] } }
before(async () => {
  process.env.VITE_API_BASE_URL = apiURL
  process.env.VITE_QUALITY_ENABLED = 'true'
  process.env.VITE_EMAIL_MODE = 'demo'
  server = await createServer({ server: { host: '127.0.0.1', port: 0, hmr: false } })
  await server.listen(); baseURL = `http://127.0.0.1:${server.httpServer.address().port}`
  // A listening socket is not a ready Vite module graph. Await real compilation
  // before browser assertions, rather than sleeping or extending page timeouts.
  await server.transformRequest('/src/main.tsx')
  await server.waitForRequestsIdle()
  browser = await chromium.launch({ channel: 'chrome', headless: true })
})
after(async () => { await browser?.close(); await server?.close() })

async function fixture({ rulesOnly = true, checkFailure = false, demoResponseLost = false } = {}) {
  const context = await browser.newContext({ viewport: { width: 1366, height: 768 } })
  const submissions = []
  const checks = { posts: 0, saved: null }
  const proofreads = { posts: [], reviews: [], reads: 0 }
  await context.route('**/*', async route => {
    const url = new URL(route.request().url())
    if (url.origin === new URL(baseURL).origin) return route.continue()
    if (url.origin !== apiURL) return route.abort()
    if (url.pathname === '/tickets') return route.fulfill({ json: [ticket] })
    if (url.pathname.endsWith('/proofread')) { proofreads.reads++; throw new Error('Retired proofreading route requested') }
    if (url.pathname.endsWith('/quality-check')) {
      if (route.request().method() === 'POST') {
        checks.posts++
        checks.saved = { id: 'check', draft_id: 'synthetic-draft', retrieval_run_id: 'synthetic-run', status: checkFailure ? 'failed' : 'completed', error_type: checkFailure ? 'timeout' : null, evaluator_model: 'synthetic-model', result: { kind: 'draft_issue_check_mvp_1', semantic_status: checkFailure ? 'failed' : 'completed', rule_issues: [], semantic_issues: checkFailure ? [] : [{ type: 'unsupported_claim', quote: draft, reason: '合成語義提醒，並非真實模型驗收。', source_ids: ['S1'], needs_human_review: true }], sources: [{ source_id: 'S1', title: '合成正式政策', version: '1', content: '符合條件後才能處理。' }] } }
      }
      if (rulesOnly && checks.saved) checks.saved.result = { ...checks.saved.result, semantic_status: 'disabled', semantic_issues: [], rule_issues: [{ type: 'citation_review', quote: '', reason: '沒有有效標籤，請人工核對；不是政策違規判定。', source_ids: [], needs_human_review: true }] }
      return route.fulfill({ json: { semantic_enabled: !rulesOnly, evaluation: checks.saved } })
    }
    if (url.pathname.endsWith('/demo-send')) {
      submissions.push(route.request().postDataJSON())
      if (demoResponseLost) return route.abort('failed')
      return route.fulfill({ json: { ...ticket, final_response: submissions[0].final_response, status: 'resolved', demo_submission: true } })
    }
    throw new Error(`Unexpected action: ${route.request().method()} ${url.pathname}`)
  })
  const page = await context.newPage()
  return { context, page, submissions, checks, proofreads }
}

test('NO-GO hides manual scoring and unvalidated AI scoring without proofreading requests or blocking human edits', async () => {
  const { context, page, proofreads, checks } = await fixture({ rulesOnly: true })
  await page.goto(`${baseURL}/tickets/101`)
  await expect(page.getByRole('region',{ name:'回覆校稿前後比較' })).toHaveCount(0)
  await expect(page.getByRole('form',{ name:/人工評分/ })).toHaveCount(0)
  await expect(page.getByRole('button',{ name:'AI 品質評估',exact:true })).toHaveCount(0)
  await expect(page.getByRole('button',{ name:'檢查 AI 草稿品質',exact:true })).toHaveCount(0)
  await expect(page.getByRole('button',{ name:'檢查草稿引用與用語',exact:true })).toBeEnabled()
  await page.locator('#agent-reply').fill('依目前可取得資料，仍需人工確認。')
  await expect(page.locator('#agent-reply')).toHaveValue('依目前可取得資料，仍需人工確認。')
  await page.setViewportSize({ width:375,height:812 })
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),true)
  await page.reload()
  await expect(page.locator('#agent-reply')).toBeEditable()
  await expect(page.getByRole('region',{ name:'回覆校稿前後比較' })).toHaveCount(0)
  assert.equal(proofreads.posts.length,0);assert.equal(proofreads.reads,0);assert.equal(checks.posts,0)
  await context.close()
})

test('frozen rules-only release is honest and persists without claiming AI semantic success', async () => {
  const { context, page, checks } = await fixture({ rulesOnly: true })
  await page.goto(`${baseURL}/tickets/101`)
  const panel = page.getByRole('region', { name: '手動 AI 草稿品質檢查' })
  await expect(panel.getByText(/AI 語義檢查尚未驗收通過/)).toBeVisible()
  await panel.getByRole('button', { name: '檢查草稿引用與用語', exact: true }).click()
  await expect(panel.getByRole('status')).toHaveText('程式規則檢查完成（未執行 AI 語義檢查）')
  await expect(panel.getByText('引用完整性待核對')).toBeVisible()
  await page.reload()
  await expect(panel.getByText('引用完整性待核對')).toBeVisible()
  assert.equal(checks.posts,1)
  await context.close()
})



test('retired score routes cannot reappear even when historical flag is true', async () => {
  const { context, page, proofreads } = await fixture()
  await page.goto(baseURL + '/quality')
  await expect(page.getByRole('button', { name: '品質管理', exact:true })).toHaveCount(0)
  await expect(page.getByText('人工品質分數', {exact:false})).toHaveCount(0)
  assert.equal(proofreads.reads,0)
  await context.close()
})

test('old semantic backend is rejected before any potentially paid POST', async () => {
  const { context, page, checks } = await fixture({rulesOnly:false})
  await page.goto(baseURL + '/tickets/101')
  await expect(page.getByRole('alert')).toContainText('無法確認檢查結果')
  await expect(page.getByRole('button',{name:'檢查 AI 草稿品質',exact:true})).toHaveCount(0)
  await page.locator('#agent-reply').fill('仍可人工修改')
  assert.equal(checks.posts,0)
  await context.close()
})

test('lost simulated send response preserves edits and reports unknown persistence, never false rejection', async () => {
  const { context, page, submissions } = await fixture({ demoResponseLost:true })
  await page.goto(baseURL + '/tickets/101')
  await page.locator('#agent-reply').fill('人工核對後的最終回覆')
  await page.getByRole('button', { name:'模擬發送並結案', exact:true }).click()
  await expect(page.getByText(/無法確認模擬發送是否已保存/)).toBeVisible()
  await expect(page.locator('#agent-reply')).toHaveValue('人工核對後的最終回覆')
  assert.equal(submissions.length,1)
  await context.close()
})
