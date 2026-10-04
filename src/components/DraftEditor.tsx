import { AlertTriangle, CheckCircle2, LoaderCircle, RotateCcw, Send, Sparkles } from 'lucide-react'
import type { Ticket } from '../types/ticket'
import { formatDate } from '../utils/ticketPresentation'
import type { ResponseOrigin } from '../utils/sessionReply'

interface EditorProps {
  ticket: Ticket
  draft: string
  onChange: (value: string) => void
  note: string
  onNoteChange: (value: string) => void
  tab: 'reply' | 'note'
  onTabChange: (value: 'reply' | 'note') => void
  isBusy: boolean
  unsaved?: boolean
  knowledgeLoading?: boolean
  onViewKnowledge?: () => void
  responseOrigin?: ResponseOrigin
}

export function DraftEditor({ ticket, draft, onChange, note, onNoteChange, tab, onTabChange, isBusy, unsaved = false, knowledgeLoading = false, onViewKnowledge, responseOrigin }: EditorProps) {
  const resolved = ticket.status === 'Resolved'
  const hasDraft = Boolean(ticket.aiSuggestedReply.trim())
  const edited = hasDraft && draft.trim() !== ticket.aiSuggestedReply.trim()
  const attribution = resolved
    ? !ticket.usedAiSuggestion ? '客服人工撰寫' : ticket.wasHumanEdited ? '客服已編輯 AI 草稿' : 'AI 建議草稿'
    : responseOrigin === 'manual' || !hasDraft ? '客服人工撰寫' : responseOrigin === 'ai_edited' || edited ? '客服已編輯 AI 草稿' : 'AI 建議草稿'
  const knowledgeLabel = ticket.knowledgeLoadError ? '參考知識：目前無法讀取' : knowledgeLoading ? '參考知識：載入中…' : ticket.relevantKnowledge.length ? `參考知識：${ticket.relevantKnowledge.length} ${ticket.documentRagMode ? '段來源' : '篇'}` : '參考知識：尚無關聯知識'
  const guidance = !resolved && unsaved ? '人工修改尚未送出；只保留於本次工作階段，重新整理會遺失。' : ticket.documentRagMode ? '來源綁定當時 AI 草稿的檢索紀錄；引用不是事實驗證。最終回覆與內部引用版本分開，仍須人工核對。' : resolved ? '參考知識顯示目前已關聯文章，不代表逐句引用或自動有據性驗證。' : hasDraft ? 'AI 草稿尚待人工確認；生成成功不代表內容正確。' : '可直接人工撰寫，不需等待 AI。修改只暫存於工作階段。'
  return <section className="reply-workspace" aria-label="人工回覆工作區">
    <div className="composer-tabs" aria-label="回覆工作區檢視"><button aria-pressed={tab === 'reply'} className={tab === 'reply' ? 'active' : ''} onClick={() => onTabChange('reply')}>{resolved ? '最終回覆' : '草稿與人工覆核'}</button><button aria-pressed={tab === 'note'} className={tab === 'note' ? 'active' : ''} onClick={() => onTabChange('note')}>工作階段備註</button></div>
    {tab === 'reply' ? <>
      {!resolved && <div className={`ai-draft-banner ${hasDraft ? '' : 'unavailable'}`}><div><Sparkles size={16} aria-hidden="true" /><span><strong>{hasDraft ? 'AI 建議草稿' : '人工撰寫回覆'}</strong><small>{hasDraft ? '由 AI 產生，寄送前請人工確認。' : '尚無 AI 草稿，你仍可人工撰寫最終回覆。'}</small></span></div><span className="draft-state">{hasDraft ? edited ? '客服編輯中' : '待人工確認' : '人工回覆'}</span></div>}
      <div className="editor-shell"><label htmlFor="agent-reply" className="editor-label">{resolved ? '已儲存的最終回覆' : '最終回覆（可編輯）'}</label><textarea id="agent-reply" value={draft} placeholder="閱讀客戶訊息與知識來源後，輸入最終回覆…" onChange={(event) => onChange(event.target.value)} readOnly={resolved || isBusy} aria-describedby="draft-guidance" /></div>
      <div className="reply-source-meta"><p>草稿來源：{attribution}</p>{onViewKnowledge ? <button type="button" className="text-button" aria-controls="knowledge-sources" aria-label={`${knowledgeLabel}；前往知識來源區，核對文章全文與適用條件`} onClick={onViewKnowledge}>{knowledgeLabel}</button> : <p>{knowledgeLabel}</p>}</div>
      <div className="editor-bottom"><p id="draft-guidance">{guidance}</p>{!resolved && hasDraft && edited && <button className="text-button" disabled={isBusy} onClick={() => { if (window.confirm('還原 AI 草稿會取代目前人工修改，是否繼續？')) onChange(ticket.aiSuggestedReply) }}><RotateCcw size={14} />還原 AI 草稿</button>}</div>
      {ticket.documentInternalReply && <details className="citation-disclosure"><summary>查看 AI 原始草稿與內部來源引用（不寄送此版本）</summary><p>引用只證明來源標記有效，不保證內容正確。人工修改後需重新核對。</p><p className="customer-body">{ticket.documentInternalReply.split(/(\[S\d+\])/g).map((part, index) => /^\[S\d+\]$/.test(part) && ticket.relevantKnowledge.some(source => source.source_label === part.slice(1, -1)) ? <button key={index} type="button" className="text-button" aria-label={`查閱來源 ${part}`} onClick={() => {
        const source = document.getElementById(`source-${part.slice(1, -1)}`)
        const sources = source?.closest('.sources-disclosure')
        if (sources instanceof HTMLDetailsElement) sources.open = true
        const content = source?.querySelector('details')
        if (content) content.open = true
        source?.scrollIntoView({ block: 'nearest' })
        source?.focus({ preventScroll: true })
      }}>{part}</button> : part)}</p></details>}
      {resolved && <div className="delivery-summary"><CheckCircle2 size={16} aria-hidden="true" /><span>客戶回覆：<strong>{ticket.emailDeliverySubmitted ? 'Email 已提交傳送' : '尚未傳送'}</strong>{ticket.emailDeliverySubmittedAt && <time dateTime={ticket.emailDeliverySubmittedAt}> · {formatDate(ticket.emailDeliverySubmittedAt)}</time>}</span></div>}
    </> : <div className="note-composer"><label htmlFor="internal-note">工作階段備註（僅本機暫存）</label><textarea id="internal-note" value={note} onChange={(event) => onNoteChange(event.target.value)} placeholder="記下此工作階段的處理重點…" /><small>切換工單仍會保留；離開工作台或重新整理後清除。尚未儲存至後端，也不會寄給客戶。</small></div>}
  </section>
}

export function HumanReviewAction({ ticket, draft, isBusy, error, onSubmit, onReview, sendUncertain = false, onConfirmUnsent }: { ticket: Ticket; draft: string; isBusy: boolean; error: string; onSubmit: () => void; onReview: () => void; sendUncertain?: boolean; onConfirmUnsent?: () => void }) {
  const resolved = ticket.status === 'Resolved'
  const email = ticket.channel === 'Email'
  if (resolved) return null
  return <footer className="human-review-bar">
    {error && <p className="resolve-error" role="alert"><AlertTriangle size={16} />{error}</p>}
    {sendUncertain && <p role="alert">寄送結果待人工確認，已暫停重寄。<button className="text-button" onClick={onConfirmUnsent}>已人工確認未寄出，解除暫停</button></p>}
    <details className="review-guide"><summary>{email ? '寄出前核對' : '確認回覆前核對'}：對題 · 有據 · 可寄<span>（人工判斷，非自動安全認證）</span></summary><dl>
      <div><dt>對題</dt><dd>回覆是否回答客戶目前問題，而非重述所有知識？</dd></div>
      <div><dt>有據</dt><dd>金額、期限、退款、補償、轉交與後續聯絡是否有依據？特別核對「一定」「保證」「我們將」「我們會」及行動的前置條件。</dd></div>
      <div><dt>可寄</dt><dd>收件人、個資、尚未處理的占位符與語氣是否適合？</dd></div>
    </dl></details>
    <div className="review-notice"><span>{email ? `人工確認後寄至 ${ticket.customerEmail || '未提供收件地址'}；提交傳送成功後才結案。` : '只儲存最終回覆並結案，不會對外傳送訊息。'}</span></div>
    {!resolved && <div className="composer-actions"><button className="button secondary" onClick={onReview}>檢視回覆</button><button className="button primary" disabled={!draft.trim() || isBusy || sendUncertain} onClick={onSubmit}>{isBusy ? <LoaderCircle size={16} className="spin" /> : email ? <Send size={16} /> : <CheckCircle2 size={16} />}{isBusy ? email ? '傳送並結案中…' : '儲存結案中…' : email ? '傳送回覆並結案' : '確認回覆並結案'}</button></div>}
  </footer>
}
