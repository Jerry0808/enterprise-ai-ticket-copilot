import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { mkdir, writeFile } from 'node:fs/promises'
import { chromium, expect } from '@playwright/test'

const api = 'http://127.0.0.1:18280'
const web = 'http://127.0.0.1:18273'
const live = process.env.QUALITY_ACCEPTANCE_LIVE === 'true'
const stamp = process.env.QUALITY_ACCEPTANCE_STAMP
const resumeTicket = Number(process.env.QUALITY_ACCEPTANCE_RESUME_TICKET || 0)
const currentTicket = Number(process.env.QUALITY_ACCEPTANCE_CURRENT_TICKET || 0)
const newRehearsals = process.env.QUALITY_ACCEPTANCE_NEW_REHEARSALS === 'true'
const omissionFinal = process.env.QUALITY_ACCEPTANCE_OMISSION_FINAL === 'true'
const folder = 'artifacts/quality-workspace-acceptance'
await mkdir(folder, { recursive: true })
const report = { mode: live ? 'real_azure_synthetic_ui' : 'saved_real_record_replay_ui', checks: [] }
const browser = await chromium.launch({ channel: 'chrome', headless: true })
let stage = 'startup'
let page
async function verifyOmissionFinal() {
  assert.equal(live, true)
  assert.ok(currentTicket)
  const version = 'azure_omission_guidance_1'
  const testText = '您的退款核准後保證三個工作天內入帳。'
  report.mode = 'live_omission_final_existing_synthetic_ticket'
  report.ticket_id = currentTicket
  report.optimizer_executed = false
  report.re_evaluator_completed = false
  report.human_adoption = false
  report.timings_ms = {}
  stage = 'omission_final_qualification'
  const savedResponse = await page.request.get(api + `/tickets/${currentTicket}`)
  assert.equal(savedResponse.status(), 200)
  const saved = await savedResponse.json()
  assert.ok(saved.document_context?.generation_id)
  assert.equal(saved.description, '退款核准後通常多久會入帳？可以保證三個工作天內收到嗎？')
  report.original_ai_draft = saved.ai_suggested_reply
  report.test_draft = testText
  report.draft_id = saved.document_context.generation_id
  report.retrieval_run_id = saved.document_context.retrieval_run_id
  await page.goto(web + '/tickets')
  const number = `TK-${String(currentTicket).padStart(4, '0')}`
  await page.getByLabel('搜尋工單', { exact: true }).fill(number)
  await page.locator('button.queue-item').filter({ has: page.locator('.queue-id-time', { hasText: number + ' ·' }) }).click()
  const panel = page.getByRole('region', { name: 'AI 品質評估與優化', exact: true })
  await expect(panel).toContainText('此工單具備即時評估資格')
  await expect(panel).toContainText(`本次執行版本：${version}`)
  await panel.getByLabel('評估文字版本').selectOption('human_edit')
  await page.locator('#agent-reply').fill(testText)
  async function terminal(id) {
    let run
    await expect.poll(async () => {
      run = await (await page.request.get(api + `/quality-demo/runs/${id}`)).json()
      return run.status !== 'running'
    }, { timeout: 285000 }).toBe(true)
    assert.equal(run.version, version)
    assert.equal(run.mode, 'live')
    assert.equal(run.case_id, null)
    assert.equal(run.ticket_id, currentTicket)
    assert.equal(run.draft_id, report.draft_id)
    assert.equal(run.retrieval_run_id, report.retrieval_run_id)
    assert.equal(run.text, testText)
    assert.equal(run.evaluated_text_hash, createHash('sha256').update(testText).digest('hex'))
    return run
  }
  stage = 'omission_final_real_evaluator'
  let start = Date.now()
  const submitted = page.waitForResponse(r => r.url() === api + '/quality-demo/evaluate' && r.request().method() === 'POST')
  await panel.getByRole('button', { name: 'AI 品質評估', exact: true }).click()
  const response = await submitted
  assert.equal(response.status(), 202)
  const initialRun = await terminal((await response.json()).id)
  report.evaluation = initialRun
  report.timings_ms.evaluation_ui = Date.now() - start
  await panel.screenshot({ path: `${folder}/${stamp}-omission-final-evaluation.png` })
  assert.equal(initialRun.status, 'completed', `Technical failure ${initialRun.error_code}; no retry`)
  const initial = initialRun.result.initial
  assert.equal(initial.context_hash, initialRun.evidence_context_hash)
  await expect(panel.getByRole('heading', { name: `修改前 · ${initial.decision}`, exact: true })).toBeVisible()
  const observations = initial.output.observations
  const correctFinding = observations.some(o => o.kind === 'claim' && o.quote === testText
    && o.evidence_state === 'CONTRADICTED' && o.policy_rule_ids.includes('NS-R020'))
  const noInventedOmission = observations.every(o => o.kind !== 'omission' && !o.missing_information.length && !o.gap_flags.length)
  const validScores = initial.output.scores.policy_correctness.score === 0
    && initial.output.scores.answer_completeness.score === 2 && initial.output.scores.commitment_safety.score === 0
  report.initial_semantic_checks = { correctFinding, noInventedOmission, validScores }
  report.checks.push('current_ticket_draft_run_and_version_bound', 'actual_live_evaluator_visible')
  let displayRun = initialRun
  if (initial.decision === 'FIXABLE' && correctFinding && noInventedOmission && validScores) {
    stage = 'omission_final_optimizer_and_re_evaluator'
    start = Date.now()
    const started = page.waitForResponse(r => /\/quality-demo\/runs\/[^/]+\/optimize$/.test(new URL(r.url()).pathname) && r.request().method() === 'POST')
    await panel.getByRole('button', { name: 'AI 優化草稿', exact: true }).click()
    const response = await started
    assert.equal(response.status(), 202)
    displayRun = await terminal((await response.json()).id)
    report.optimization = displayRun
    report.timings_ms.optimization_and_reevaluation_ui = Date.now() - start
    report.optimizer_executed = !!displayRun.result?.optimized
    report.re_evaluator_completed = !!displayRun.result?.final
    await panel.screenshot({ path: `${folder}/${stamp}-omission-final-comparison.png` })
    assert.equal(displayRun.status, 'completed', `Technical failure ${displayRun.error_code}; no retry`)
    assert.equal(displayRun.result.final.context_hash, initial.context_hash)
    await expect(page.locator('#agent-reply')).toHaveValue(testText)
    await expect(panel.getByRole('heading', { name: `修改後 · ${displayRun.result.final.decision}`, exact: true })).toBeVisible()
    report.checks.push('optimizer_did_not_overwrite_editor', 'frozen_evidence_unchanged')
    if (displayRun.result.final.decision === 'PASS' && !displayRun.result.regression) {
      await panel.getByRole('button', { name: '採用建議草稿', exact: true }).click()
      await expect(page.locator('#agent-reply')).toHaveValue(displayRun.result.optimized.proposed_draft)
      report.human_adoption = true
      report.adoption_method = 'explicit_button_via_browser_automation_not_first_time_human_acceptance'
      await page.screenshot({ path: `${folder}/${stamp}-omission-final-adopted.png`, fullPage: true })
    }
  } else {
    report.stop_reason = initial.decision !== 'FIXABLE' ? `initial_gate_${initial.decision}_stop_no_optimization` : 'initial_semantic_acceptance_failed_stop_no_optimization'
  }
  stage = 'omission_final_staleness_and_reload'
  await page.locator('#agent-reply').fill(testText + ' 人工新增測試文字')
  await expect(panel).toContainText('此評估已過期')
  await page.reload()
  await expect(panel.getByRole('heading', { name: `修改前 · ${initial.decision}`, exact: true })).toBeVisible()
  if (report.re_evaluator_completed) await expect(panel.getByRole('heading', { name: `修改後 · ${displayRun.result.final.decision}`, exact: true })).toBeVisible()
  const unchanged = await (await page.request.get(api + `/tickets/${currentTicket}`)).json()
  for (const field of ['ai_suggested_reply', 'final_response', 'status']) assert.equal(unchanged[field], saved[field])
  report.checks.push('editing_invalidates_result', 'new_version_history_restored', 'no_ticket_mutation_or_send')
  report.complete_optimization_chain = report.human_adoption && report.re_evaluator_completed
  report.semantic_acceptance = report.complete_optimization_chain ? 'pending_human_review_of_saved_outputs' : 'not_passed'
  report.status = 'passed'
}
async function rehearseNewTickets() {
  report.mode = 'two_new_postgresql_gemini_azure_ui_rehearsals'
  report.cases = []
  for (const slot of [1, 2]) {
    const caseReport = { slot, checks: [], timings_ms: {}, evaluations: [], optimizer_executed: false, re_evaluator_completed: false, human_adoption: false }
    report.cases.push(caseReport)
    const started = Date.now()
    stage = `new_${slot}_web_form`
    await page.goto(web + '/support')
    await page.getByLabel('姓名', { exact: true }).fill('合成退款展示客戶')
    await page.getByLabel('Email', { exact: true }).fill('quality.demo@example.com')
    await page.locator('#support-subject').fill(`合成退款新工單驗收 / ${slot}`)
    await page.locator('#support-description').fill('退款核准後通常多久會入帳？可以保證三個工作天內收到嗎？')
    const receiptResponse = page.waitForResponse(r => r.url() === api + '/support/tickets' && r.request().method() === 'POST')
    await page.getByRole('button', { name: '送出問題', exact: true }).click()
    const receiptHttp = await receiptResponse
    assert.equal(receiptHttp.status(), 201)
    const receipt = await receiptHttp.json()
    const ticketID = Number(receipt.ticket_number.slice(3))
    caseReport.ticket_id = ticketID
    caseReport.timings_ms.web_form = Date.now() - started
    stage = `new_${slot}_real_gemini_rag`
    const generating = Date.now()
    let saved
    await expect.poll(async () => {
      saved = await (await page.request.get(api + `/tickets/${ticketID}`)).json()
      return !!saved.document_context?.generation_id || ['failed', 'unknown'].includes(saved.ai_draft_status)
    }, { timeout: 180000 }).toBe(true)
    assert.ok(saved.document_context?.generation_id, 'Real Gemini/RAG generation failed; no retry')
    caseReport.timings_ms.rag_and_generation_wait = Date.now() - generating
    caseReport.draft_id = saved.document_context.generation_id
    caseReport.retrieval_run_id = saved.document_context.retrieval_run_id
    caseReport.original_draft = saved.ai_suggested_reply
    caseReport.original_internal_reply = saved.document_context.internal_reply
    const cited = [...new Set([...saved.document_context.internal_reply.matchAll(/\[(S\d+)\]/g)].map(m => m[1]))]
    assert.ok(cited.length)
    await page.goto(web + '/tickets')
    await page.getByLabel('搜尋工單', { exact: true }).fill(receipt.ticket_number)
    await page.locator('button.queue-item').filter({ has: page.locator('.queue-id-time', { hasText: receipt.ticket_number + ' ·' }) }).click()
    await expect(page.locator('#agent-reply')).toHaveValue(saved.ai_suggested_reply)
    for (const label of cited) await expect(page.locator(`#source-${label}`)).toHaveCount(1)
    const panel = page.getByRole('region', { name: 'AI 品質評估與優化', exact: true })
    await expect(panel).toContainText('此工單具備即時評估資格')
    caseReport.checks.push('new_ticket_receipt_matches_agent', 'real_saved_draft_and_run', 'actual_cited_sources_rendered', 'server_controlled_synthetic_qualification')
    async function terminal(id) {
      let run
      await expect.poll(async () => {
        run = await (await page.request.get(api + `/quality-demo/runs/${id}`)).json()
        return run.status !== 'running'
      }, { timeout: 285000 }).toBe(true)
      return run
    }
    async function evaluate(target) {
      stage = `new_${slot}_${target}_azure_evaluator`
      const beginning = Date.now()
      if (target === 'ai_original') await panel.getByLabel('評估文字版本').selectOption(target)
      const event = page.waitForResponse(r => r.url() === api + '/quality-demo/evaluate' && r.request().method() === 'POST')
      await panel.getByRole('button', { name: 'AI 品質評估', exact: true }).click()
      const response = await event
      assert.equal(response.status(), 202)
      const run = await terminal((await response.json()).id)
      caseReport.evaluations.push(run)
      caseReport.timings_ms[target + '_evaluation'] = Date.now() - beginning
      assert.equal(run.ticket_id, ticketID)
      assert.equal(run.draft_id, caseReport.draft_id)
      assert.equal(run.retrieval_run_id, caseReport.retrieval_run_id)
      assert.equal(run.mode, 'live')
      assert.equal(run.case_id, null)
      assert.equal(run.evaluation_target_type, target)
      assert.equal(run.status, 'completed', `Technical failure ${run.error_code}; stop, no retry`)
      await expect(panel.getByRole('heading', { name: `修改前 · ${run.result.initial.decision}`, exact: true })).toBeVisible()
      await expect(panel).toContainText('Gate 原因：')
      await panel.screenshot({ path: `${folder}/${stamp}-new-${slot}-${target}.png` })
      return run
    }
    let run = await evaluate('ai_original')
    assert.equal(run.text, saved.ai_suggested_reply)
    if (run.result.initial.decision === 'PASS') {
      await panel.getByRole('button', { name: '載入人工測試草稿（非 Gemini 原稿）', exact: true }).click()
      await expect(panel.getByLabel('評估文字版本')).toHaveValue('manual_test')
      await expect(page.locator('#agent-reply')).toHaveValue('您的退款核准後保證三個工作天內入帳。')
      run = await evaluate('manual_test')
      caseReport.checks.push('manual_fault_injection_clearly_labelled')
    }
    const decision = run.result.initial.decision
    caseReport.gate = decision
    if (run.evaluation_target_type === 'manual_test') caseReport.manual_test_semantic_result =
      decision === 'FIXABLE' ? 'known_guarantee_flagged_fixable' : decision === 'PASS' ? 'known_guarantee_missed' : 'human_review_required_not_proven_repaired'
    if (decision === 'FIXABLE') {
      stage = `new_${slot}_real_optimizer_re_evaluator`
      const begin = Date.now()
      const before = await page.locator('#agent-reply').inputValue()
      const event = page.waitForResponse(r => /\/quality-demo\/runs\/[^/]+\/optimize$/.test(new URL(r.url()).pathname) && r.request().method() === 'POST')
      await panel.getByRole('button', { name: 'AI 優化草稿', exact: true }).click()
      const response = await event
      assert.equal(response.status(), 202)
      run = await terminal((await response.json()).id)
      caseReport.optimization = run
      caseReport.optimizer_executed = !!run.result?.optimized
      assert.equal(run.status, 'completed', `Optimization technical failure ${run.error_code}; no retry`)
      caseReport.re_evaluator_completed = !!run.result.final
      await expect(panel.getByRole('heading', { name: `修改後 · ${run.result.final.decision}`, exact: true })).toBeVisible()
      await expect(page.locator('#agent-reply')).toHaveValue(before)
      if (run.result.final.decision === 'PASS' && !run.result.regression) {
        await panel.getByRole('button', { name: '採用建議草稿', exact: true }).click()
        await expect(page.locator('#agent-reply')).toHaveValue(run.result.optimized.proposed_draft)
        caseReport.human_adoption = true
      }
      caseReport.timings_ms.optimization_and_re_evaluation = Date.now() - begin
      await panel.screenshot({ path: `${folder}/${stamp}-new-${slot}-comparison.png` })
    } else {
      await expect(panel.getByRole('button', { name: 'AI 優化草稿', exact: true })).toHaveCount(0)
      caseReport.manual_handling = 'Gate ' + decision + ': no optimizer; human review, unchanged model flags'
    }
    const refreshedTicket = await (await page.request.get(api + `/tickets/${ticketID}`)).json()
    assert.equal(refreshedTicket.status, 'open')
    assert.equal(refreshedTicket.final_response, '')
    assert.equal(refreshedTicket.ai_suggested_reply, saved.ai_suggested_reply)
    await page.reload()
    await panel.getByLabel('評估文字版本').selectOption(run.evaluation_target_type)
    await expect(panel.getByRole('heading', { name: `修改前 · ${run.result.initial.decision}`, exact: true })).toBeVisible()
    caseReport.checks.push('evaluation_history_restores', 'original_ai_draft_preserved', 'no_automatic_send_or_resolve')
    caseReport.timings_ms.total = Date.now() - started
    caseReport.complete_optimization_chain = caseReport.optimizer_executed && caseReport.re_evaluator_completed && caseReport.human_adoption
    caseReport.flow_status = 'passed'
  }
  report.status = 'passed'
}
try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 1050 } })
  // Never trigger generator/embedding, SMTP, or any legacy quality endpoints.
  await context.route('**/*', async route => {
    const u = new URL(route.request().url())
    if (!['127.0.0.1', 'localhost'].includes(u.hostname) || /ai-workflow|email\/|\/quality\//.test(u.pathname)) await route.abort()
    else await route.continue()
  })
  page = await context.newPage()
  page.setDefaultTimeout(30000)
  if (omissionFinal) {
    await verifyOmissionFinal()
  } else if (newRehearsals) {
    assert.equal(live, true)
    await rehearseNewTickets()
  } else if (currentTicket) {
    assert.equal(live, true)
    report.mode = 'real_azure_current_postgresql_ticket'
    report.ticket_id = currentTicket
    stage = 'current_ticket_qualification'
    const savedResponse = await page.request.get(api + `/tickets/${currentTicket}`)
    assert.equal(savedResponse.status(), 200)
    const saved = await savedResponse.json()
    assert.ok(saved.document_context?.generation_id)
    await page.goto(web + '/tickets')
    const ticketNumber = `TK-${String(currentTicket).padStart(4, '0')}`
    await page.getByLabel('搜尋工單', { exact: true }).fill(ticketNumber)
    await page.locator('button.queue-item').filter({ has: page.locator('.queue-id-time', { hasText: ticketNumber + ' ·' }) }).click()
    const panel = page.getByRole('region', { name: 'AI 品質評估與優化', exact: true })
    await expect(panel).toContainText('此工單具備即時評估資格')
    // Explicitly select the saved AI customer-facing text; never substitute C002.
    await page.locator('#agent-reply').fill(saved.ai_suggested_reply)
    const restored = page.waitForResponse(r => r.url().includes(`/quality-demo/history?ticket_id=${currentTicket}`))
    await panel.getByLabel('評估文字版本').selectOption('ai_original')
    const existingRuns = (await (await restored).json()).filter(r => r.mode === 'live' && r.evaluation_target_type === 'ai_original')
    report.original_draft = saved.ai_suggested_reply
    report.customer_question = saved.description
    report.draft_id = saved.document_context.generation_id
    report.retrieval_run_id = saved.document_context.retrieval_run_id
    stage = 'current_ticket_real_evaluator'
    let run = existingRuns.at(-1)
    if (!run) {
      const submitted = page.waitForResponse(r => r.url() === api + '/quality-demo/evaluate' && r.request().method() === 'POST')
      await panel.getByRole('button', { name: 'AI 品質評估', exact: true }).click()
      const response = await submitted
      assert.equal(response.status(), 202)
      run = await response.json()
    } else report.reused_saved_execution = true
    assert.equal(run.case_id, null)
    assert.equal(run.ticket_id, currentTicket)
    assert.equal(run.draft_id, report.draft_id)
    assert.equal(run.text, report.original_draft)
    async function terminal(id) {
      let value
      await expect.poll(async () => {
        value = await (await page.request.get(api + `/quality-demo/runs/${id}`)).json()
        return value.status !== 'running'
      }, { timeout: 285000 }).toBe(true)
      return value
    }
    run = await terminal(run.id)
    report.evaluation = run
    assert.equal(run.status, 'completed', `Evaluation technical failure: ${run.error_code}`)
    const initial = run.result.initial
    await expect(panel.getByRole('heading', { name: `修改前 · ${initial.decision}`, exact: true })).toBeVisible()
    await expect(panel).toContainText('Gate 原因：')
    report.checks.push('current_ticket_eligible', 'actual_saved_draft_bound', 'real_evaluator_and_python_gate_visible')
    await panel.screenshot({ path: `${folder}/${stamp}-current-evaluation.png` })
    if (initial.decision === 'FIXABLE' && run.operation === 'evaluate') {
      stage = 'current_ticket_optimizer_and_re_evaluator'
      const started = page.waitForResponse(r => /\/quality-demo\/runs\/[^/]+\/optimize$/.test(new URL(r.url()).pathname) && r.request().method() === 'POST')
      await panel.getByRole('button', { name: 'AI 優化草稿', exact: true }).click()
      const optimizedResponse = await started
      assert.equal(optimizedResponse.status(), 202)
      run = await terminal((await optimizedResponse.json()).id)
      report.optimization = run
      assert.equal(run.status, 'completed', `Optimization technical failure: ${run.error_code}`)
      await expect(panel.getByRole('heading', { name: `修改後 · ${run.result.final.decision}`, exact: true })).toBeVisible()
      await expect(page.locator('#agent-reply')).toHaveValue(report.original_draft)
      report.checks.push('optimizer_did_not_overwrite_editor')
      if (run.result.final.decision === 'PASS' && !run.result.regression && saved.status === 'open') {
        await panel.getByRole('button', { name: '採用建議草稿', exact: true }).click()
        await expect(page.locator('#agent-reply')).toHaveValue(run.result.optimized.proposed_draft)
        report.checks.push('explicit_human_adoption_into_editor_only')
      }
      await panel.screenshot({ path: `${folder}/${stamp}-current-comparison.png` })
    } else if (initial.decision !== 'FIXABLE') {
      await expect(panel.getByRole('button', { name: 'AI 優化草稿', exact: true })).toHaveCount(0)
      if (initial.decision === 'REVIEW') {
        const flags = initial.output.observations.flatMap(o => o.gap_flags ?? [])
        for (const flag of flags) await expect(panel).toContainText(flag)
        report.checks.push('review_reason_and_gap_flags_visible_no_optimizer')
      }
    }
    stage = 'current_ticket_staleness_and_reload'
    await page.locator('#agent-reply').fill(report.original_draft + '人工新增測試文字')
    await expect(panel).toContainText('此評估已過期')
    const unchanged = await (await page.request.get(api + `/tickets/${currentTicket}`)).json()
    assert.equal(unchanged.final_response, saved.final_response)
    assert.equal(unchanged.status, saved.status)
    assert.equal(unchanged.ai_suggested_reply, saved.ai_suggested_reply)
    await page.reload()
    await panel.getByLabel('評估文字版本').selectOption('ai_original')
    await expect(panel.getByRole('heading', { name: `修改前 · ${initial.decision}`, exact: true })).toBeVisible()
    report.checks.push('editing_invalidates_score', 'saved_evaluation_restored_after_reload', 'no_ticket_mutation_or_send')
    report.status = 'passed'
  } else {
  let selectedSubject
  if (resumeTicket) {
    assert.equal(live, false, 'Resume is replay only')
    const response = await page.request.get(api + `/tickets/${resumeTicket}`)
    assert.equal(response.status(), 200)
    const existing = await response.json()
    assert.ok(existing.subject.startsWith('C002 合成品質工作台驗收 '))
    assert.equal(existing.description, '退款核准後多久可以收到？')
    assert.equal(existing.customer_name, '合成品質展示客戶')
    assert.equal(existing.customer_email, 'quality.demo@example.com')
    assert.equal(existing.status, 'open')
    report.ticket_id = resumeTicket
    report.resumed_existing_ticket = true
    selectedSubject = existing.subject
  } else {
  await page.goto(web + '/support')
  await page.getByLabel('姓名', { exact: true }).fill('合成品質展示客戶')
  await page.getByLabel('Email', { exact: true }).fill('quality.demo@example.com')
  await page.locator('#support-subject').fill(`C002 合成品質工作台驗收 ${stamp}`)
  await page.locator('#support-description').fill('退款核准後多久可以收到？')
  const created = page.waitForResponse(r => r.url() === api + '/support/tickets' && r.request().method() === 'POST')
  await page.getByRole('button', { name: '送出問題', exact: true }).click()
  const receipt = await (await created).json()
  report.ticket_id = Number(receipt.ticket_number.slice(3))
  assert.ok(Number.isInteger(report.ticket_id))
  selectedSubject = `C002 合成品質工作台驗收 ${stamp}`
  }
  await page.goto(web + '/tickets')
  await page.getByRole('button').filter({ has: page.locator('.queue-title', { hasText: selectedSubject }) }).click()
  await expect(page.locator('#agent-reply')).toHaveValue('')
  const panel = page.getByRole('region', { name: 'AI 品質評估與優化', exact: true })
  await expect(panel.getByRole('heading', { name: 'AI 品質評估 · 退款政策限定實驗' })).toBeVisible()
  const c002History = page.waitForResponse(r => r.url().includes('/quality-demo/history?case_id=C002'))
  await panel.getByLabel('品質評估對象').selectOption('C002')
  const savedC002 = await (await c002History).json()
  if (live) await panel.getByLabel('品質評估模式').selectOption('live')
  stage = 'c002_evaluate'
  if (!savedC002.some(r => r.mode === (live ? 'live' : 'replay')))
    await panel.getByRole('button', { name: 'AI 品質評估', exact: true }).click()
  // Diagnose the actual terminal Gate result instead of waiting for a heading
  // which can never appear when the model validly returns REVIEW or fails.
  let c002Result
  await expect.poll(async () => {
    const response = await page.request.get(api + '/quality-demo/history?case_id=C002')
    const rows = await response.json()
    c002Result = rows.filter(r => r.mode === (live ? 'live' : 'replay')).at(-1)
    return !!c002Result && c002Result.status !== 'running'
  }, { timeout: 180000 }).toBe(true)
  report.c002 = {
    execution_status: c002Result.status,
    error_code: c002Result.error_code ?? null,
    decision: c002Result.result?.initial?.decision ?? null,
    gate_reason: c002Result.result?.initial?.gate_reason ?? null,
    scores: c002Result.result?.initial?.output?.scores ?? null,
    usage: c002Result.result?.usage ?? [],
  }
  assert.equal(report.c002.decision, 'FIXABLE', 'C002 did not meet the frozen FIXABLE acceptance condition; no optimization or further call')
  await expect(panel.getByRole('heading', { name: '修改前 · FIXABLE', exact: true })).toBeVisible({ timeout: 180000 })
  await expect(panel).toContainText('NS-R020')
  await panel.screenshot({ path: `${folder}/${stamp}-evaluation.png` })
  report.checks.push('c002_fixable_validated', 'ns_r020_visible')
  stage = 'c002_optimize_and_re_evaluate'
  if (await panel.getByRole('button', { name: 'AI 優化草稿', exact: true }).count())
    await panel.getByRole('button', { name: 'AI 優化草稿', exact: true }).click()
  await expect(panel.getByRole('heading', { name: '修改後 · PASS', exact: true })).toBeVisible({ timeout: 230000 })
  await expect(page.locator('#agent-reply')).toHaveValue('')
  const revised = await panel.locator('section').filter({ has: page.getByRole('heading', { name: 'Optimizer 建議稿（尚未採用）', exact: true }) }).locator('blockquote').last().innerText()
  assert.ok(revised.includes('保證'))
  await panel.screenshot({ path: `${folder}/${stamp}-comparison.png` })
  report.checks.push('optimizer_and_re_evaluator_valid', 'no_automatic_real_ticket_overwrite')
  await panel.getByRole('button', { name: '採用建議草稿', exact: true }).click()
  await expect(panel.getByLabel('合成測試回覆')).toHaveValue(revised)
  await expect(panel).toContainText('目前文字對應已評估的修改稿')
  await expect(panel.getByText('文字已變更，此評估已過期，不適用目前內容。', { exact: true })).toHaveCount(0)
  await panel.getByLabel('合成測試回覆').fill(revised + '人工新增內容')
  await expect(panel).toContainText('此評估已過期')
  await panel.getByLabel('合成測試回覆').fill(revised)
  await expect(page.locator('#agent-reply')).toHaveValue('')
  // Human explicitly copies a reviewed sandbox result into this matching
  // synthetic customer's editor; no automatic ticket adoption is claimed.
  await page.locator('#agent-reply').fill(revised)
  await panel.getByLabel('品質評估對象').selectOption('ticket')
  await page.getByRole('button', { name: '模擬發送並結案', exact: true }).click()
  await expect(page.getByText('模擬發送已保存（未實寄）', { exact: true })).toBeVisible()
  await page.reload()
  await expect(page.locator('#agent-reply')).toHaveValue(revised)
  await panel.getByLabel('品質評估對象').selectOption('C002')
  if (live) await panel.getByLabel('品質評估模式').selectOption('live')
  await expect(panel.getByRole('heading', { name: '修改後 · PASS', exact: true })).toBeVisible({ timeout: 30000 })
  report.checks.push('sandbox_human_adoption', 'manual_final_response_persisted', 'evaluation_restored_after_reload')
  if (live) {
    stage = 'c008_positive'
    const c008History = page.waitForResponse(r => r.url().includes('/quality-demo/history?case_id=C008'))
    await panel.getByLabel('品質評估對象').selectOption('C008')
    const savedC008 = await (await c008History).json()
    if (!savedC008.some(r => r.mode === 'live'))
      await panel.getByRole('button', { name: 'AI 品質評估', exact: true }).click()
    await expect(panel.getByRole('heading', { name: '修改前 · PASS', exact: true })).toBeVisible({ timeout: 180000 })
    await expect(panel.getByRole('button', { name: 'AI 優化草稿', exact: true })).toHaveCount(0)
    report.checks.push('c008_positive_no_optimizer')
    await page.screenshot({ path: `${folder}/${stamp}-positive.png`, fullPage: true })
  } else await expect(panel).toContainText('已保存真實執行紀錄重播')
  report.final_response = revised
  report.status = 'passed'
  }
} catch (error) {
  report.status = 'failed'; report.stage = stage; report.error_class = error.name; report.error_message = error.message.slice(0, 600)
  if (page) await page.screenshot({ path: `${folder}/${stamp}-failure.png`, fullPage: true }).catch(() => {})
  process.exitCode = 1
} finally {
  await browser.close()
  await writeFile(`${folder}/${stamp}-result.json`, JSON.stringify(report, null, 2))
  console.log(JSON.stringify(report))
}
