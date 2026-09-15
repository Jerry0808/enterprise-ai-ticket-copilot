import { chromium } from '@playwright/test'
import { mkdir } from 'node:fs/promises'
import { resolve } from 'node:path'

const projectRoot = resolve(import.meta.dirname, '..')
const outputDirectory = resolve(projectRoot, 'outputs')
const browserPath = resolve(projectRoot, 'work', 'pw-browsers')
process.env.PLAYWRIGHT_BROWSERS_PATH = browserPath

await mkdir(outputDirectory, { recursive: true })

const browser = await chromium.launch({ headless: true })
const context = await browser.newContext({ viewport: { width: 1600, height: 1000 }, deviceScaleFactor: 1 })
const page = await context.newPage()
const consoleErrors = []
const pageErrors = []

page.on('console', (message) => {
  if (message.type() === 'error') consoleErrors.push(message.text())
})
page.on('pageerror', (error) => pageErrors.push(error.message))

const assert = (condition, message) => {
  if (!condition) throw new Error(message)
}

const assertNoHorizontalOverflow = async (label) => {
  const dimensions = await page.evaluate(() => ({
    clientWidth: document.documentElement.clientWidth,
    scrollWidth: document.documentElement.scrollWidth,
  }))
  assert(dimensions.scrollWidth <= dimensions.clientWidth, `${label} has horizontal overflow: ${JSON.stringify(dimensions)}`)
  return dimensions
}

const ticketButton = () => page.locator('nav button').filter({ hasText: '工單' })

try {
  await page.goto('http://127.0.0.1:5173/', { waitUntil: 'networkidle' })
  await page.getByRole('heading', { name: '客服營運總覽' }).waitFor()
  const initialMetrics = await page.locator('.metrics-grid').innerText()
  assert(initialMetrics.includes('已結案\n2'), 'Initial resolved metric should be 2 in a fresh browser context')
  await assertNoHorizontalOverflow('Dashboard')
  await page.screenshot({ path: resolve(outputDirectory, 'dashboard.png'), fullPage: true })

  await ticketButton().click()
  await page.getByRole('main').filter({ has: page.locator('.agent-workspace') }).waitFor().catch(() => {})
  await page.locator('.agent-workspace').waitFor()
  await page.locator('.queue-item').first().waitFor()

  const columnLayout = await page.evaluate(() => {
    const selectors = ['.ticket-queue', '.human-work-area', '.copilot-panel']
    return Object.fromEntries(selectors.map((selector) => {
      const rect = document.querySelector(selector)?.getBoundingClientRect()
      return [selector, rect ? { left: rect.left, right: rect.right, width: rect.width, height: rect.height } : null]
    }))
  })
  assert(columnLayout['.ticket-queue']?.width >= 280, 'Ticket queue is narrower than intended')
  assert(columnLayout['.human-work-area']?.width >= 480, 'Human work area is not visually dominant enough')
  assert(columnLayout['.copilot-panel']?.width >= 340, 'AI Copilot rail is narrower than intended')
  assert(columnLayout['.copilot-panel']?.right <= 1600, 'AI Copilot rail is clipped outside the viewport')
  await assertNoHorizontalOverflow('Ticket workspace')
  await page.screenshot({ path: resolve(outputDirectory, 'ticket-agent-workspace.png'), fullPage: true })

  await page.locator('.queue-item').filter({ hasText: '訂單還沒收到' }).click()
  await page.getByRole('heading', { name: '訂單還沒收到' }).waitFor()

  const queueSearch = page.getByRole('textbox', { name: '搜尋工單' })
  await queueSearch.fill('帳號')
  assert(await page.locator('.queue-item').count() === 1, 'Search should narrow the queue to one matching ticket')
  await queueSearch.fill('')
  await page.getByRole('button', { name: /高優先/ }).click()
  assert(await page.locator('.queue-item').count() === 1, 'High-priority filter should show one open high-priority ticket initially')
  await page.getByRole('button', { name: /全部/ }).click()
  assert(await page.locator('.queue-item').count() === 4, 'All filter should restore all initial tickets')

  await page.getByRole('button', { name: '建立工單' }).click()
  await page.getByRole('dialog').waitFor()
  await page.getByRole('button', { name: '填入示範案例' }).click()
  await page.getByLabel('客戶姓名*').waitFor()
  assert(await page.getByLabel('客戶姓名*').inputValue() === '王先生', 'Primary demo customer was not filled')
  assert(await page.getByLabel('來源 Channel*').inputValue() === 'Web Form', 'Primary demo channel should be Web Form')
  await page.screenshot({ path: resolve(outputDirectory, 'create-ticket-flow.png'), fullPage: true })
  await page.getByRole('button', { name: '建立並分析' }).click()

  await page.getByRole('heading', { name: '付款一直失敗' }).waitFor()
  assert((await page.locator('.analysis-card').innerText()).includes('Payment'), 'Payment category is missing')
  assert((await page.locator('.analysis-card').innerText()).includes('High'), 'High priority is missing')
  assert((await page.locator('.knowledge-section').innerText()).includes('KB-PAY-001'), 'Relevant payment knowledge is missing')
  assert(await page.getByText('需人工確認後送出', { exact: true }).isVisible(), 'Human Review notice is missing')

  const reply = page.getByLabel('AI 建議回覆')
  const originalReply = await reply.inputValue()
  assert(originalReply.trim().length > 0, 'AI suggested reply was not loaded into the editor')
  const humanEdit = '\n\n我們會優先協助您確認，並持續追蹤處理進度。'
  const editedReply = `${originalReply}${humanEdit}`
  await reply.fill(editedReply)
  await page.getByText('已偵測到人工修改', { exact: true }).waitFor()
  await page.getByRole('button', { name: '儲存草稿' }).click()
  await page.getByRole('button', { name: '草稿已儲存' }).waitFor()
  await page.getByRole('button', { name: '確認並送出' }).click()

  await page.getByText('已由人工確認並送出', { exact: true }).waitFor()
  await page.getByText('已解決', { exact: true }).first().waitFor()
  assert(await reply.isEditable() === false, 'Resolved final response must not remain editable')
  await page.screenshot({ path: resolve(outputDirectory, 'resolved-ticket-state.png'), fullPage: true })

  await page.getByRole('button', { name: '儀表板' }).click()
  await page.getByRole('heading', { name: '客服營運總覽' }).waitFor()
  const updatedMetrics = await page.locator('.metrics-grid').innerText()
  assert(updatedMetrics.includes('已結案\n3'), 'Resolved metric did not increase after approval')
  await page.screenshot({ path: resolve(outputDirectory, 'dashboard-after-resolution.png'), fullPage: true })

  await page.reload({ waitUntil: 'networkidle' })
  const reloadedMetrics = await page.locator('.metrics-grid').innerText()
  assert(reloadedMetrics.includes('已結案\n3'), 'Resolved metric did not persist after reload')
  await ticketButton().click()
  await page.getByRole('heading', { name: '付款一直失敗' }).waitFor()
  assert(await page.getByText('已由人工確認並送出', { exact: true }).isVisible(), 'Resolved ticket state did not persist after reload')
  assert((await page.getByLabel('AI 建議回覆').inputValue()).includes('我們會優先協助您確認'), 'Edited final response did not persist after reload')

  await page.setViewportSize({ width: 1440, height: 900 })
  await assertNoHorizontalOverflow('Ticket workspace at 1440x900')
  const responsiveBounds = await page.evaluate(() => {
    const workspace = document.querySelector('.agent-workspace')?.getBoundingClientRect()
    const editor = document.querySelector('.editor-shell')?.getBoundingClientRect()
    return { workspace: workspace && { left: workspace.left, right: workspace.right }, editor: editor && { left: editor.left, right: editor.right, width: editor.width } }
  })
  assert(responsiveBounds.workspace?.left >= 0 && responsiveBounds.workspace?.right <= 1440, 'Responsive workspace is clipped')
  assert(responsiveBounds.editor?.width > 300 && responsiveBounds.editor?.right <= 1440, 'Reply editor is clipped at 1440x900')

  assert(consoleErrors.length === 0, `Browser console errors: ${consoleErrors.join(' | ')}`)
  assert(pageErrors.length === 0, `Page errors: ${pageErrors.join(' | ')}`)

  console.log(JSON.stringify({
    result: 'passed',
    initialResolved: 2,
    updatedResolved: 3,
    persisted: true,
    consoleErrors,
    pageErrors,
    columnLayout,
    screenshots: [
      'outputs/dashboard.png',
      'outputs/ticket-agent-workspace.png',
      'outputs/create-ticket-flow.png',
      'outputs/resolved-ticket-state.png',
      'outputs/dashboard-after-resolution.png',
    ],
  }, null, 2))
} finally {
  await browser.close()
}
