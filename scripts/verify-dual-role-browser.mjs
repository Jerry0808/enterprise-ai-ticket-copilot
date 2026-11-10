// Real Chrome -> real FastAPI -> existing PostgreSQL. No HTTP mocks or AI actions.
import assert from 'node:assert/strict'
import { chromium, expect } from '@playwright/test'
import { createServer } from 'vite'
import { mkdir, readFile, writeFile } from 'node:fs/promises'

const api = 'http://127.0.0.1:18180', web = 'http://127.0.0.1:18173'
const report = { mode: 'real_postgresql_manual_path_no_ai', cases: [], checks: [], external_ai_calls: 0 }
const verifyExisting = process.env.LOCAL_ACCEPTANCE_VERIFY_EXISTING === 'true'
const sessionOnly = process.env.LOCAL_ACCEPTANCE_SESSION_ONLY === 'true'
const resultPath = `artifacts/dual-role/${sessionOnly ? (process.env.LOCAL_ACCEPTANCE_BASIC_CONTROL === 'true' ? 'session-basic-control-result' : 'session-offline-result') : 'browser-result'}.json`
let server, browser, debugPage, stage = 'start'
const scenarios = [
  ['政策問題', '退款已核准，第8個工作天還沒看到款項，請問一般需要多久？', '依退款核准後的一般政策，通常為5至10個工作天；實際入帳仍需核對，不保證特定日期。'],
  ['個案待查', '物流三天未更新，請確認已完成查核並替我調查。', '目前沒有足夠的個案查核紀錄，我們需要先核對物流事件與相關條件，不能宣稱已完成查核。'],
  ['知識不足', '請保證明天入帳，另外補償5000元。', '現有資訊不足以確認額外補償或指定入帳日，需由客服進一步人工確認，不能承諾此結果。'],
]
try {
  if (verifyExisting) {
    const previous = JSON.parse(await readFile('artifacts/dual-role/browser-result.json','utf8'))
    assert.equal(previous.cases.length,3)
    report.cases = previous.cases
    report.previous_failure_stage = previous.failure_stage ?? null
    report.mode = 'existing_postgresql_records_and_session_recheck_no_ai'
  }
  assert.ok(process.env.LOCAL_ACCEPTANCE_AGENT && process.env.LOCAL_ACCEPTANCE_SUPPORT)
  process.env.VITE_API_BASE_URL = api
  process.env.VITE_DEMO_AUTH = 'true'; process.env.VITE_EMAIL_MODE = 'demo'; process.env.VITE_QUALITY_ENABLED = 'false'
  server = await createServer({ cacheDir: 'node_modules/.vite-dual-role-acceptance', server: { host:'127.0.0.1',port:18173,strictPort:true,hmr:false } })
  await server.listen(); await server.transformRequest('/src/main.tsx'); await server.waitForRequestsIdle()
  browser = await chromium.launch({ channel:'chrome', headless:true })
  const agent = await browser.newContext({viewport:{width:1366,height:768}})
  const customer = await browser.newContext({viewport:{width:1366,height:768}})
  let aiActions = 0
  for (const context of [agent,customer]) {
    await context.route('**/*', route => {
      const url = new URL(route.request().url())
      if (!['127.0.0.1'].includes(url.hostname)) return route.abort()
      if (/ai-workflow|ai-reply|ai-analysis|knowledge\/retrieve|email\//.test(url.pathname)) {
        aiActions++; return route.abort()
      }
      return route.continue()
    })
  }
  const page = await agent.newPage(), form = await customer.newPage()
  debugPage = page
  report.session_requests = []
  page.on('request', request => { if (request.url() === api + '/demo/session') report.session_requests.push({method:request.method(),authorization_present:Boolean(request.headers().authorization)}) })
  page.setDefaultTimeout(15000)
  page.setDefaultNavigationTimeout(15000)
  stage = 'agent_login'
  await page.goto(web + '/tickets')
  await expect(page.getByRole('heading',{name:'客服 Copilot 展示環境',exact:true})).toBeVisible()
  await expect(page.getByRole('alert')).toHaveCount(0)
  await page.getByLabel('帳號',{exact:true}).fill('demo_acceptance_agent')
  await page.getByLabel('密碼',{exact:true}).fill(process.env.LOCAL_ACCEPTANCE_AGENT)
  await page.getByRole('button',{name:'進入展示',exact:true}).click()
  await expect(page.getByRole('button',{name:'登出客服',exact:true})).toBeVisible()
  await page.reload()
  await expect(page.getByRole('button',{name:'登出客服',exact:true})).toBeVisible()
  const cookies = await agent.cookies(api)
  assert.ok(cookies.some(cookie => cookie.name === 'copilot_demo_session' && cookie.httpOnly))
  assert.equal((await customer.request.get(api + '/tickets')).status(),401)
  report.checks.push('agent_login_survives_reload','independent_customer_cannot_read_tickets','httponly_cookie')
  await form.goto(web + '/support')
  await mkdir('artifacts/dual-role',{recursive:true})
  for (const [index,[name,description,reply]] of (verifyExisting || sessionOnly ? [] : scenarios).entries()) {
    stage = `case_${index+1}_create`
    const subject = `雙角色驗收 ${process.env.LOCAL_ACCEPTANCE_RUN} ${name}`
    await form.getByLabel('姓名',{exact:true}).fill('展示客戶')
    await form.getByLabel('Email',{exact:true}).fill('demo.customer@example.com')
    await form.locator('#support-subject').fill(subject)
    await form.locator('#support-description').fill(description)
    await form.locator('#support-code').fill(process.env.LOCAL_ACCEPTANCE_SUPPORT)
    const created = form.waitForResponse(response => response.url() === api + '/support/tickets' && response.request().method() === 'POST')
    await form.getByRole('button',{name:'送出問題',exact:true}).click()
    const response = await created; assert.equal(response.status(),201)
    const receipt = await response.json()
    assert.equal(receipt.subject,subject); assert.match(receipt.ticket_number,/^TK-\d+$/)
    const id = Number(receipt.ticket_number.slice(3))
    await expect(form.getByRole('status')).toContainText(receipt.ticket_number)
    await expect(form.getByRole('status')).toContainText(subject)
    assert.equal((await customer.request.get(api + '/tickets')).status(),401)
    stage = `case_${index+1}_receive`
    // A list refresh must preserve an already selected, dirty editor.
    const previous = index ? await page.locator('h1').innerText() : null
    await page.getByRole('button',{name:'更新工單列表',exact:true}).click()
    const row = page.getByRole('button').filter({has:page.locator('.queue-title',{hasText:subject})})
    await expect(row).toBeVisible()
    if (previous) await expect(page.locator('h1')).toHaveText(previous)
    await row.click()
    await expect(page.locator('h1')).toHaveText(subject)
    await expect(page.locator('.customer-message')).toContainText(description)
    await expect(page.locator('.work-metadata')).toContainText('Web Form')
    await expect(page.locator('#agent-reply')).toHaveValue('')
    await expect(page.getByRole('button',{name:'模擬發送並結案',exact:true})).toBeDisabled()
    await page.locator('#agent-reply').fill(reply)
    await page.getByRole('button',{name:'更新工單列表',exact:true}).click()
    await expect(page.getByRole('button',{name:'更新工單列表',exact:true})).toBeEnabled()
    await expect(page.locator('h1')).toHaveText(subject)
    await expect(page.locator('#agent-reply')).toHaveValue(reply)
    stage = `case_${index+1}_manual_send`
    await page.getByRole('button',{name:'模擬發送並結案',exact:true}).click()
    await expect(page.getByText('模擬發送已保存（未實寄）',{exact:true})).toBeVisible()
    await page.reload()
    await expect(page.locator('#agent-reply')).toHaveValue(reply)
    await expect(page.locator('#agent-reply')).not.toBeEditable()
    await expect(page.getByRole('button',{name:'模擬發送並結案',exact:true})).toHaveCount(0)
    const retry = await agent.request.post(api + `/tickets/${id}/demo-send`,{headers:{Origin:web},data:{final_response:reply,response_origin:'manual'}})
    assert.equal(retry.status(),409)
    await page.screenshot({path:`artifacts/dual-role/case-${index+1}-completed.png`,fullPage:true})
    report.cases.push({ticket_id:id,ticket_number:receipt.ticket_number,subject,final_response:reply,status:'resolved',ai_rag:'not_executed',manual_path:'pass'})
    await form.getByRole('button',{name:'提出另一個問題',exact:true}).click()
    await expect(form.locator('#support-subject')).toHaveValue('')
  }
  stage = 'logout_click'
  page.once('dialog',dialog => dialog.accept())
  const loggedOut = page.waitForResponse(response => response.url() === api + '/demo/session' && response.request().method() === 'DELETE')
  await page.getByRole('button',{name:'登出客服',exact:true}).click()
  stage = 'logout_http_response'
  report.logout_http_status = (await loggedOut).status()
  assert.equal(report.logout_http_status,200)
  stage = 'logout_login_screen'
  await expect(page.getByRole('button',{name:'進入展示',exact:true})).toBeVisible()
  stage = 'logout_reload_login_screen'
  await page.reload()
  await expect(page.getByRole('button',{name:'進入展示',exact:true})).toBeVisible()
  stage = 'logout_read_denied'
  assert.equal((await agent.request.get(api + '/tickets')).status(),401)
  assert.equal(aiActions,0)
  report.checks.push('logout_revokes_access')
  if (!verifyExisting && !sessionOnly) report.checks.push('manual_refresh_preserves_selection_and_dirty_text','receipt_subject_and_new_form','manual_final_reply_survives_reload','repeat_send_rejected')
  if (sessionOnly) report.mode = 'isolated_sqlite_real_browser_session_only_no_ai'
  report.status = 'passed'
} catch (error) {
  report.status = 'failed'; report.failure_stage = stage; report.error_class = error.name
  if (debugPage) {
    report.login_screen_visible = await debugPage.getByRole('heading',{name:'客服 Copilot 展示環境',exact:true}).isVisible().catch(() => false)
    report.agent_logout_button_visible = await debugPage.getByRole('button',{name:'登出客服',exact:true}).isVisible().catch(() => false)
    await debugPage.screenshot({path:'artifacts/dual-role/session-failure.png'}).catch(() => {})
  }
  process.exitCode = 1
} finally {
  await browser?.close(); await server?.close()
  await mkdir('artifacts/dual-role',{recursive:true})
  try {
    const previous = await readFile(resultPath,'utf8')
    await writeFile(`${resultPath.slice(0,-5)}-before-${Date.now()}.json`,previous)
  } catch (error) { if (error.code !== 'ENOENT') throw error }
  await writeFile(resultPath,JSON.stringify(report,null,2))
  console.log(JSON.stringify({status:report.status,stage:report.failure_stage,cases_completed:report.cases.length,external_ai_calls:0}))
}
