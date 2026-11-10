// Deterministic rendering checks. No browser, network, AI, or business mutations.
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'

let server
let components
before(async () => {
  server = await createServer({ server: { middlewareMode: true }, appType: 'custom' })
  components = {
    ...await server.ssrLoadModule('/src/components/TicketWorkspace.tsx'),
    ...await server.ssrLoadModule('/src/components/DraftEditor.tsx'),
    ...await server.ssrLoadModule('/src/components/TicketHeader.tsx'),
    ...await server.ssrLoadModule('/src/components/TicketContext.tsx'),
    ...await server.ssrLoadModule('/src/utils/sessionReply.ts'),
    ...await server.ssrLoadModule('/src/utils/aiReplyFormatting.ts'),
    ...await server.ssrLoadModule('/src/utils/citedSources.ts'),
  }
})
after(async () => { await server?.close() })

const ticket = {
  backendId: 101, id: 'TK-0101', customerName: 'Synthetic Agent Test', customerEmail: 'test@example.com', subject: '合成測試工單', message: '退款尚未入帳', channel: 'Web Form', createdAt: '2026-10-01T01:00:00Z', category: 'Refund', priority: 'Medium', status: 'Open', aiSummary: '', relevantKnowledge: [], aiSuggestedReply: '', finalResponse: '', usedAiSuggestion: false, wasHumanEdited: false, emailDeliverySubmitted: false, emailDeliverySubmittedAt: null,
}
const render = (name, props) => renderToStaticMarkup(createElement(components[name], props))
const workspaceProps = (value = ticket) => ({ tickets: [value], selectedTicket: value, search: '', statusFilter: 'All', onSearchChange() {}, onFilterChange() {}, onSelectTicket() {}, onCreate() {}, onResolve() {}, onRetry() {}, isLoading: false, loadError: '', aiPipelineStates: {}, sessionReplies: {}, onEditReply() {} })

test('Retrieved is not Cited: refund references deduplicate, exclude unknowns and show honest empty state', () => {
  const candidates = ['退款 SOP', '退款政策', '付款政策', '配送政策', '知識不足指引'].map((title, i) => ({
    id: `chunk-${i}`, title, category: 'Refund', content: '合成政策', source_label: `S${i + 1}`,
  }))
  const base = { ...ticket, documentRagMode: true, aiSuggestedReply: '核准後通常五至十個工作天。', relevantKnowledge: candidates }
  for (const [internal, expected] of [
    ['核准後通常五至十個工作天。[S1][S2][S3][S1]', ['S1', 'S2', 'S3']],
    ['核准後通常五至十個工作天。[S1][S7]', ['S1']],
    ['目前需要人工確認。', []],
    ['目前需要人工確認。[S7]', []],
  ]) {
    const value = { ...base, documentInternalReply: internal }
    assert.deepEqual(components.citedSources(value).map(source => source.source_label), expected)
    const html = render('TicketWorkspace', workspaceProps(value))
    if (expected.length) assert.ok(html.includes(`${expected.length} 筆已引用`))
    else assert.match(html, /此草稿尚無可驗證引用來源/)
    for (let i = 1; i <= 7; i++) {
      assert.equal(html.includes(`id="source-S${i}"`), expected.includes(`S${i}`))
    }
    assert.match(html, /<textarea[^>]*>核准後通常五至十個工作天。<\/textarea>/)
    assert.equal(value.relevantKnowledge.length, 5)
  }
})

test('saved AI paragraph escapes become newlines without decoding HTML or other escapes', () => {
  const normalize = components.normalizeAiReplyNewlines
  assert.equal(normalize('第一段\\n\\n第二段[S1]'), '第一段\n\n第二段[S1]')
  assert.equal(normalize('第一段\\r\\n第二段'), '第一段\n第二段')
  assert.equal(normalize('第一段\n\n第二段'), '第一段\n\n第二段')
  assert.equal(normalize('<script>\\u0041\\t</script>'), '<script>\\u0041\\t</script>')
  const html = render('TicketWorkspace', workspaceProps({ ...ticket,
    aiSuggestedReply: normalize('第一段\\n\\n第二段') }))
  assert.doesNotMatch(html, /\\n/)
})

test('document sources expose version/page/section and internal citations never enter final editor', () => {
  const value = { ...ticket, documentRagMode: true, documentInternalReply: '如核准才退款。[S1] <script>alert(1)</script>',
    aiSuggestedReply: '如核准才退款。', relevantKnowledge: [{ id: 'synthetic-chunk', source_label: 'S1',
      title: '<img src=x onerror=alert(1)>', category: 'Refund', content: '如核准才退款。',
      document_version: '2.0.0', page_start: 1, page_end: 2, section_title: '退款前提', source_type: 'policy' }] }
  const html = render('TicketWorkspace', workspaceProps(value))
  assert.match(html, /第 1–2 頁/)
  assert.match(html, /v2\.0\.0/)
  assert.match(html, /正式政策/)
  assert.match(html, /id="source-S1" tabindex="-1"/)
  assert.match(html, /aria-label="查閱來源 \[S1\]"/)
  assert.match(html, /<textarea[^>]*>如核准才退款。<\/textarea>/)
  assert.doesNotMatch(html, /<script\b|<img\b[^>]*onerror/)
  assert.match(html, /不寄送此版本/)
  assert.match(html, /引用只證明來源標記有效，不保證內容正確/)
})

test('security audit payloads stay text across customer, AI, reply and knowledge fields', () => {
  for (const payload of ['<script>alert(1)</script>', '<img src=x onerror=alert(1)>', '<a href="javascript:alert(1)">click</a>']) {
    const value = { ...ticket, subject: payload, customerName: payload, message: payload,
      aiSummary: payload, aiSuggestedReply: payload, finalResponse: payload,
      relevantKnowledge: [{ id: 'SECURITY-KB', title: payload, category: 'Refund', content: payload }] }
    for (const status of ['Open', 'Resolved']) {
      const html = render('TicketWorkspace', workspaceProps({ ...value, status }))
      assert.doesNotMatch(html, /<script\b|<img\b[^>]*onerror|<a\b[^>]*href="javascript:/i)
      assert.match(html, /&lt;(?:script|img|a)\b/)
    }
  }
})

test('open non-email Ticket keeps editable manual response and internal Resolve semantics', () => {
  const html = render('TicketWorkspace', workspaceProps())
  assert.match(html, /待處理/)
  assert.match(html, /確認回覆並結案/)
  assert.match(html, /不會對外傳送訊息/)
  assert.match(html, /尚未產生 AI 建議草稿/)
  assert.doesNotMatch(html, /readonly=""/i)
})
test('Email human action explicitly sends; no automatic send claim', () => {
  const html = render('TicketWorkspace', workspaceProps({ ...ticket, channel: 'Email' }))
  assert.match(html, /傳送回覆並結案/)
  assert.match(html, /提交傳送成功後才結案/)
  assert.match(html, /disabled=""/)
})
test('resolved attribution uses backend flags, not presence of an AI draft', () => {
  for (const [used, edited, label] of [[false, false, '客服人工撰寫'], [true, false, 'AI 建議草稿'], [true, true, '客服已編輯 AI 草稿']]) {
    const html = render('DraftEditor', { ticket: { ...ticket, status: 'Resolved', usedAiSuggestion: used, wasHumanEdited: edited, aiSuggestedReply: 'existing draft' }, draft: 'saved final response', note: '', tab: 'reply', onChange() {}, onNoteChange() {}, onTabChange() {}, isBusy: false })
    assert.match(html, new RegExp(label))
    assert.match(html, /草稿來源：/)
    assert.doesNotMatch(html, /回覆來源/)
    assert.match(html, /尚未傳送/)
    assert.match(html, /readonly=""/i)
  }
})

test('source display uses actual linked article counts, never sentence citations', () => {
  for (const count of [0, 1, 3]) {
    const value = { ...ticket, aiSuggestedReply: '您好。\n\n請確認退款日期。', relevantKnowledge: Array.from({ length: count }, (_, i) => ({ id: `KB-${i}`, title: `知識 ${i}`, category: 'Refund', content: '若超過處理期間，才進一步確認。' })) }
    const html = render('TicketWorkspace', workspaceProps(value))
    assert.match(html, new RegExp(count ? `參考知識：${count} 篇` : '參考知識：尚無關聯知識'))
    assert.match(html, /草稿來源：AI 建議草稿/)
    assert.doesNotMatch(html, /\[1\]|\[2\]|\[3\]|相似度|信心分數/)
    assert.match(html, /<textarea[^>]*>您好。\n\n請確認退款日期。<\/textarea>/)
    assert.equal((html.match(/class="knowledge-match"/g) || []).length, count)
  }
})

test('knowledge loading and failure do not pretend zero persisted sources', () => {
  for (const failure of [false, true]) {
    const value = { ...ticket, knowledgeLoadError: failure }
    const html = render('TicketWorkspace', { ...workspaceProps(value), isLoading: !failure })
    assert.match(html, new RegExp(failure ? '參考知識：目前無法讀取' : '參考知識：載入中…'))
    assert.doesNotMatch(html, /參考知識：尚無關聯知識|參考知識：0 篇/)
  }
})

test('open draft attribution reflects current human editing, without new backend states', () => {
  for (const [ai, draft, label] of [['', '人工回覆', '客服人工撰寫'], ['AI 原稿', 'AI 原稿', 'AI 建議草稿'], ['AI 原稿', '人工修改', '客服已編輯 AI 草稿']]) {
    const html = render('DraftEditor', { ticket: { ...ticket, aiSuggestedReply: ai }, draft, note: '', tab: 'reply', onChange() {}, onNoteChange() {}, onTabChange() {}, isBusy: false })
    assert.match(html, new RegExp(`草稿來源：${label}`))
    assert.doesNotMatch(html, /回覆來源/)
  }
})

test('knowledge shortcut is a native keyboard button with an accessible focus target', () => {
  const html = render('TicketWorkspace', workspaceProps())
  assert.match(html, /<button type="button"[^>]*aria-controls="knowledge-sources"[^>]*aria-label="[^\"]*前往知識來源區/)
  assert.match(html, /<section id="knowledge-sources" tabindex="-1"[^>]*aria-labelledby="knowledge-title"/)
})

test('malicious knowledge title, ID and content remain escaped article text', () => {
  const untrusted = '<script>alert(1)</script><img src=x onerror="alert(1)">'
  const value = { ...ticket, relevantKnowledge: [{ id: untrusted, title: untrusted, category: 'Refund', content: untrusted }] }
  const html = render('TicketWorkspace', workspaceProps(value))
  assert.match(html, /參考知識：1 篇/)
  assert.match(html, /&lt;script&gt;/)
  assert.doesNotMatch(html, /<script>|<img src=x/)
})
test('resolved workspace displays the saved backend response and no send action', () => {
  const html = render('TicketWorkspace', workspaceProps({ ...ticket, status: 'Resolved', finalResponse: 'backend-approved response', emailDeliverySubmitted: true, emailDeliverySubmittedAt: '2026-10-01T02:00:00Z' }))
  assert.match(html, /backend-approved response/)
  assert.match(html, /Email 已提交傳送/)
  assert.doesNotMatch(html, />傳送回覆並結案<|>確認回覆並結案</)
})
test('explicit AI failure keeps linked evidence and manual response available', () => {
  const value = { ...ticket, relevantKnowledge: [{ id: 'KB-PAY-003', title: '重複扣款排查', category: 'Payment', content: '已連結的證據內容' }] }
  const html = render('TicketWorkspace', { ...workspaceProps(value), aiPipelineStates: { [value.id]: { stage: 'reply', status: 'error', message: 'AI 建議回覆目前無法產生。你仍可人工撰寫最終回覆。' } } })
  assert.match(html, /已連結的證據內容/)
  assert.match(html, /人工撰寫最終回覆/)
  assert.match(html, /class="failed"/)
})
test('analysis is optional and never a missing workflow prerequisite', () => {
  const html = render('TicketHeader', { ticket })
  assert.match(html, /class="pending"/)
  assert.doesNotMatch(html, /class="failed"/)
  assert.doesNotMatch(html, /AI 分析|未取得/)
  const value = { ...ticket, aiSuggestedReply: '請提供退款日期。', relevantKnowledge: [{ id: 'KB', title: '退款', content: '核准後才退款。' }] }
  const workspace = render('TicketWorkspace', workspaceProps(value))
  assert.doesNotMatch(workspace, /AI 輔助內容尚未完整|尚未取得|AI 案件摘要/)
  assert.ok(workspace.indexOf('id="customer-message-title"') < workspace.indexOf('id="agent-reply"'))
  assert.ok(workspace.indexOf('id="agent-reply"') < workspace.indexOf('id="knowledge-sources"'))
  assert.match(workspace, /知識已檢索/)
  assert.match(workspace, /草稿已產生/)
})

test('optional insights retain summary or category but never priority or missing-data warnings', () => {
  const empty = { ...ticket, category: 'Other', priority: 'High' }
  assert.equal(render('AIAnalysisPanel', { ticket: empty }), '')
  for (const value of [
    { ...ticket, aiSummary: '退款已核准，客戶詢問時程。', priority: 'High' },
    { ...ticket, aiSummary: '', category: 'Refund', priority: 'High' },
    { ...ticket, aiSummary: '客戶詢問時程。', category: 'Other', priority: 'Medium' },
  ]) {
    const html = render('TicketWorkspace', workspaceProps(value))
    assert.match(html, /案件輔助資訊/)
    assert.doesNotMatch(html, /優先級|高優先|queue-priority|分析失敗|尚未取得/)
    if (value.aiSummary) assert.ok(html.includes(value.aiSummary))
    if (value.category === 'Refund') assert.match(html, /<dt>分類<\/dt><dd>Refund<\/dd>/)
  }
})
test('Knowledge read failure is distinct from no matches and offers read-only retry', () => {
  const html = render('KnowledgeMatches', { ticket: { ...ticket, knowledgeLoadError: true }, onRetry() {}, isReloading: false })
  assert.match(html, /不代表工單沒有知識來源/)
  assert.match(html, /重新讀取/)
  assert.doesNotMatch(html, /尚無已連結的知識來源/)
})

test('human edits, including clearing the editor, beat late AI updates', () => {
  for (const text of ['人工先寫的回覆', '']) {
    const replies = components.editReply(ticket, {}, text)
    const updated = { ...ticket, aiSuggestedReply: '晚到的 AI 草稿' }
    assert.equal(components.replyText(updated, replies), text)
    assert.equal(replies[ticket.id].baseline, '')
    assert.equal(components.replyOrigin(updated, replies), 'manual')
  }
})

test('provenance follows the captured editor source, not existence of a late AI draft', () => {
  const initial = { ...ticket, aiSuggestedReply: 'AI text' }
  assert.equal(components.replyOrigin(initial, {}), 'ai_direct')
  let replies = components.editReply(initial, {}, 'Edited text')
  assert.equal(components.replyOrigin(initial, replies), 'ai_edited')
  replies = components.editReply(initial, replies, '')
  replies = components.editReply(initial, replies, 'Human rewrite')
  assert.equal(components.replyOrigin(initial, replies), 'manual')
})
test('dirty state uses the edit-time baseline, not a late AI response', () => {
  const initial = { ...ticket, aiSuggestedReply: '原始草稿' }
  let replies = components.editReply(initial, {}, '人工修改')
  assert.equal(components.hasUnsavedReply(initial, replies), true)
  replies = components.editReply({ ...initial, aiSuggestedReply: '新的草稿' }, replies, '原始草稿')
  assert.equal(components.hasUnsavedReply(initial, replies), false)
})
test('per-ticket drafts remain independent and resolved data is server authoritative', () => {
  const other = { ...ticket, id: 'TK-0102' }
  let replies = components.editReply(ticket, {}, '第一封人工回覆')
  replies = components.editReply(other, replies, '第二封人工回覆')
  assert.equal(components.replyText(ticket, replies), '第一封人工回覆')
  assert.equal(components.replyText(other, replies), '第二封人工回覆')
  const resolved = { ...ticket, status: 'Resolved', finalResponse: '後端已保存的回覆' }
  assert.equal(components.replyText(resolved, replies), resolved.finalResponse)
  assert.equal(components.hasUnsavedReply(resolved, replies), false)
})
test('loading AI never locks manual input or a nonblank human send action', () => {
  const replies = components.editReply(ticket, {}, '人工回覆')
  const html = render('TicketWorkspace', { ...workspaceProps(), sessionReplies: replies, aiPipelineStates: { [ticket.id]: { stage: 'analysis', status: 'processing', message: '流程處理中' } } })
  assert.doesNotMatch(html, /readonly=""/i)
  assert.match(html, /人工回覆<\/textarea>/)
  assert.match(html, /class="button primary"><.*確認回覆並結案/)
  assert.match(html, /只保留於本次工作階段/)
})
test('review guide makes conditions explicit without mandatory checkboxes or safety claims', () => {
  const html = render('HumanReviewAction', { ticket, draft: '人工回覆', isBusy: false, error: '', onSubmit() {}, onReview() {} })
  assert.match(html, /對題 · 有據 · 可寄/)
  assert.match(html, /前置條件/)
  assert.match(html, /非自動安全認證/)
  assert.doesNotMatch(html, /type="checkbox"|系統已確認安全/)
})
test('policy emphasis preserves exact raw text and safely escapes HTML', () => {
  const text = '若確認異常才處理。不得保證期限。只有核准後應執行。<script>alert(1)</script>'
  const html = render('PolicyText', { text })
  assert.match(html, /class="policy-word">若<\/strong>/)
  assert.doesNotMatch(html, /<script>/)
  const decoded = html.replace(/<[^>]*>/g, '').replaceAll('&lt;', '<').replaceAll('&gt;', '>')
  assert.equal(decoded, text)
})
test('original customer message and AI output remain escaped text, never executable HTML', () => {
  const untrusted = '<img src=x onerror="alert(1)"><script>window.bad=true</script>'
  const value = { ...ticket, message: untrusted, aiSuggestedReply: untrusted }
  const html = render('TicketWorkspace', workspaceProps(value))
  assert.doesNotMatch(html, /<img src=x|<script>/)
  assert.match(html, /&lt;img/)
  assert.match(html, /&lt;script&gt;/)
})
