import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'
import { readFile } from 'node:fs/promises'

let server, modules
before(async () => {
  server = await createServer({ server: { middlewareMode: true }, appType: 'custom' })
  modules = {
    ...await server.ssrLoadModule('/src/utils/operationalPresentation.ts'),
    ...await server.ssrLoadModule('/src/components/DashboardPage.tsx'),
    ...await server.ssrLoadModule('/src/components/AnalyticsPage.tsx'),
    ...await server.ssrLoadModule('/src/components/KnowledgePage.tsx'),
    ...await server.ssrLoadModule('/src/services/knowledgeCatalog.ts'),
  }
})
after(async () => { await server?.close() })
const ticket = { id: 'TK-1', backendId: 1, subject: '退款尚未入帳', channel: 'Email', status: 'Open', createdAt: '2026-10-02T01:00:00Z', aiSuggestedReply: '待核對草稿', finalResponse: '', priority: 'Medium', relevantKnowledge: [] }
const props = { tickets: [ticket], isLoading: false, loadError: '', onRetry() {}, onOpen() {}, onTickets() {}, onCreate() {} }
const render = (name, input) => renderToStaticMarkup(createElement(modules[name], input))

test('operational counters and queue use actual state; priority never chooses review work', () => {
  const values = [ticket, { ...ticket, id: '2', priority: 'High', aiSuggestedReply: '', createdAt: '2026-10-03T01:00:00Z' }, { ...ticket, id: '3', status: 'Resolved', finalResponse: '人工回覆', usedAiSuggestion: false }]
  const data = modules.operationalSummary(values, new Date('2026-10-04T12:00:00Z'))
  assert.deepEqual([data.total, data.open, data.review, data.resolved, data.recent], [3, 2, 1, 1, 3])
  assert.equal(modules.workQueue(values)[0].id, 'TK-1')
  assert.equal(data.origins[0].count, 1)
  const html = render('DashboardPage', props)
  assert.match(html, /已有 AI 草稿，尚未結案/)
  assert.match(html, /非今日完成/)
  assert.doesNotMatch(html, /高優先待處理|需要優先處理|Medium|Other/)
})

test('recent count excludes old/invalid/future timestamps, without mutating inputs', () => {
  const values = [ticket, { ...ticket, createdAt: '2020-01-01' }, { ...ticket, createdAt: 'invalid' }, { ...ticket, createdAt: '2099-01-01' }]
  const before = JSON.stringify(values)
  assert.equal(modules.operationalSummary(values, new Date('2026-10-04T12:00:00Z')).recent, 1)
  modules.workQueue(values)
  assert.equal(JSON.stringify(values), before)
})

test('origins require resolved final response; multiple chunks count once per ticket document/version', () => {
  const source = { title: '退款政策', document_version: '2.0.0' }
  const values = [
    { ...ticket, documentRagMode: true, relevantKnowledge: [source, source] },
    { ...ticket, status: 'Resolved', finalResponse: '回覆', usedAiSuggestion: true, wasHumanEdited: true },
    { ...ticket, status: 'Resolved', finalResponse: '回覆', usedAiSuggestion: true, wasHumanEdited: false },
    { ...ticket, documentRagMode: true, relevantKnowledge: [source], knowledgeLoadError: true },
    { ...ticket, status: 'Resolved', finalResponse: '' },
  ]
  const data = modules.operationalSummary(values)
  assert.deepEqual(data.origins.map(row => row.count), [0, 1, 1])
  assert.deepEqual(data.documents, [{ label: '退款政策 · v2.0.0', count: 1 }])
  assert.equal(data.sourceFailures, 1)
  const html = render('AnalyticsPage', { ...props, tickets: values })
  assert.match(html, /非歷次檢索總量/)
  assert.match(html, /統計不完整/)
  assert.doesNotMatch(html, /AI adoption|AI 準確率|節省工時|知識缺口率/)
})

test('empty, loading, and error data states remain distinct, not fake zero KPIs', () => {
  assert.match(render('DashboardPage', { ...props, tickets: [] }), /目前沒有等待人工處理的案件/)
  assert.match(render('AnalyticsPage', { ...props, tickets: [] }), /尚無工單可統計/)
  assert.match(render('AnalyticsPage', props), /尚無已結案回覆可供分析/)
  for (const name of ['DashboardPage', 'AnalyticsPage']) {
    assert.match(render(name, { ...props, isLoading: true }), /role="status"/)
    const failure = render(name, { ...props, loadError: '無法連線' })
    assert.match(failure, /role="alert"/)
    assert.match(failure, /重新載入/)
    assert.doesNotMatch(failure, /目前沒有待處理案件|尚無工單可統計/)
  }
})

test('frozen catalogue reads all seven actual documents, twelve sections and existing PDF/page metadata', async () => {
  const originalFetch = globalThis.fetch
  let documents
  try {
    globalThis.fetch = async url => ({ ok: true, json: async () => JSON.parse(await readFile(new URL(`../../${String(url).replace(/^\//, '')}`, import.meta.url), 'utf8')) })
    documents = await modules.loadKnowledgeCatalog()
  } finally { globalThis.fetch = originalFetch }
  assert.equal(documents.length, 7)
  assert.equal(documents.reduce((sum, doc) => sum + doc.sections.length, 0), 12)
  assert.deepEqual(new Set(documents.map(doc => doc.authority)), new Set(['policy', 'sop', 'reference']))
  for (const doc of documents) {
    assert.equal(doc.version, '2.0.0')
    assert.ok(doc.pdfUrl.endsWith('.pdf'))
    assert.ok(doc.pageCount > 0)
    for (const section of doc.sections) assert.ok(section.pageStart >= 1 && section.pageEnd <= doc.pageCount && section.paragraphs.length > 0)
  }
  const html = render('KnowledgeCatalog', { documents })
  assert.match(html, /7 份正式文件/)
  assert.match(html, /12 個可檢索章節/)
  assert.match(html, /正式政策|內部作業程序|服務指引/)
  assert.doesNotMatch(html, />Active<|<button[^>]*>[^<]*(?:發布|上傳)/)
})

test('catalogue native disclosures and PDF links remain safe; malicious text never becomes HTML', () => {
  const payload = '<img src=x onerror=alert(1)>'
  const documents = [{ key: 'fake', title: payload, authority: 'policy', version: '2', filename: 'fake.pdf', pdfUrl: '/safe.pdf', pageCount: 1,
    sections: [{ key: 'one', title: payload, pageStart: 1, pageEnd: 1, paragraphs: ['<script>alert(1)</script>', '<a href="javascript:alert(1)">click</a>'] }] }]
  const html = render('KnowledgeCatalog', { documents })
  assert.match(html, /<details/)
  assert.match(html, /<summary/)
  assert.match(html, /rel="noopener noreferrer"/)
  assert.doesNotMatch(html, /<script\b|<img\b|href="javascript:/)
  assert.match(html, /&lt;script/)
  assert.match(render('KnowledgeCatalog', { documents: [] }), /目前沒有可檢視的知識文件/)
})

test('sparse analytics uses compact counts, no zero bars, and honest response empty state', () => {
  const html = render('AnalyticsPage', props)
  assert.match(html, /compact-count/)
  assert.doesNotMatch(html, />0 件</)
  assert.match(html, /尚無已結案回覆可供分析/)
  assert.match(html, /合成評估案件/)
  assert.doesNotMatch(html, /Document RAG V2|Canonical|Embedding|RetrievalRun/)
  assert.match(render('DashboardPage', props), /客服營運總覽|需要人工處理/)
})
