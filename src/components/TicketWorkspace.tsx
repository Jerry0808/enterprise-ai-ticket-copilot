import { useState } from 'react'
import { ArrowLeft, Bot, Check, CheckCircle2, Clock3, FileText, Mail, PencilLine, Sparkles, UserRound } from 'lucide-react'
import type { Ticket } from '../types/ticket'

interface Props {
  ticket: Ticket
  onBack: () => void
  onResolve: (ticketId: string, finalResponse: string) => void
}

export function TicketWorkspace({ ticket, onBack, onResolve }: Props) {
  const [draft, setDraft] = useState(ticket.finalResponse || ticket.aiSuggestedReply)
  const [saved, setSaved] = useState(false)

  const hasChanged = draft.trim() !== ticket.aiSuggestedReply.trim()

  return (
    <main className="workspace-page">
      <div className="workspace-topbar">
        <button className="back-button" onClick={onBack}><ArrowLeft size={18} /> 返回工單列表</button>
        <div className="workspace-actions">
          <span className={`status-pill ${ticket.status.toLowerCase()}`}>{ticket.status === 'Open' ? <Clock3 size={14} /> : <CheckCircle2 size={14} />}{ticket.status}</span>
          {ticket.status === 'Open' && <button className="button primary" disabled={!draft.trim()} onClick={() => { onResolve(ticket.id, draft.trim()); setSaved(true) }}><Check size={17} />核准並結案</button>}
        </div>
      </div>

      <header className="ticket-heading">
        <div>
          <p className="eyebrow">{ticket.id} · {ticket.channel}</p>
          <h1>{ticket.subject}</h1>
          <div className="ticket-meta"><span><UserRound size={15} />{ticket.customerName}</span><span><Mail size={15} />{ticket.customerEmail || '未提供 Email'}</span><span>{new Intl.DateTimeFormat('zh-TW', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }).format(new Date(ticket.createdAt))}</span></div>
        </div>
        <div className="heading-badges"><span className={`priority-badge ${ticket.priority.toLowerCase()}`}>{ticket.priority} priority</span><span className="category-badge">{ticket.category}</span></div>
      </header>

      <div className="workspace-grid">
        <div className="workspace-column">
          <section className="panel message-panel">
            <div className="panel-title"><div className="panel-icon neutral"><FileText size={18} /></div><div><h2>原始客戶訊息</h2><p>未經修改的來源內容</p></div></div>
            <blockquote>{ticket.message}</blockquote>
          </section>

          <section className="panel">
            <div className="panel-title"><div className="panel-icon ai"><Sparkles size={18} /></div><div><h2>AI 分析</h2><p>協助理解，不取代人工判斷</p></div><span className="mock-label">DETERMINISTIC MOCK</span></div>
            <div className="analysis-summary"><span>摘要</span><p>{ticket.aiSummary || 'AI 分析暫時無法取得，請人工閱讀原始訊息。'}</p></div>
            <div className="analysis-fields"><div><span>分類</span><strong>{ticket.category}</strong></div><div><span>優先級</span><strong className={`priority-text ${ticket.priority.toLowerCase()}`}>{ticket.priority}</strong></div></div>
          </section>

          <section className="panel">
            <div className="panel-title"><div className="panel-icon knowledge"><FileText size={18} /></div><div><h2>相關知識</h2><p>根據工單分類取得的內部指引</p></div></div>
            {ticket.relevantKnowledge.length ? ticket.relevantKnowledge.map((entry) => (
              <article className="knowledge-card" key={entry.id}><div><span>{entry.id}</span><strong>{entry.title}</strong></div><p>{entry.content}</p></article>
            )) : <p className="empty-state">目前沒有相符的知識內容，請依人工判斷處理。</p>}
          </section>
        </div>

        <div className="workspace-column sticky-column">
          <section className="panel reply-panel">
            <div className="panel-title"><div className="panel-icon ai"><Bot size={19} /></div><div><h2>{ticket.status === 'Resolved' ? '最終回覆' : 'AI 建議回覆'}</h2><p>{ticket.status === 'Resolved' ? '已經人工核准並保存' : '送出前必須由客服人員確認'}</p></div></div>
            <div className="human-banner"><PencilLine size={16} /><span><strong>Human review required</strong> — AI 只提供草稿，不會自動傳送。</span></div>
            <label className="reply-label" htmlFor="reply">{ticket.status === 'Resolved' ? '已核准內容' : '可直接編輯草稿'}</label>
            <textarea id="reply" className="reply-editor" value={draft} onChange={(e) => { setDraft(e.target.value); setSaved(false) }} readOnly={ticket.status === 'Resolved'} />
            <div className="reply-footer">
              <span className={hasChanged || ticket.wasHumanEdited ? 'edited-indicator active' : 'edited-indicator'}><PencilLine size={14} />{hasChanged || ticket.wasHumanEdited ? '已偵測到人工修改' : '尚未修改 AI 草稿'}</span>
              {ticket.status === 'Open' && <button className="button primary wide" disabled={!draft.trim()} onClick={() => { onResolve(ticket.id, draft.trim()); setSaved(true) }}><Check size={17} />核准並結案</button>}
            </div>
            {(saved || ticket.status === 'Resolved') && <div className="resolved-notice"><CheckCircle2 size={18} /><div><strong>回覆已核准，工單已結案</strong><span>Final Response 已保存，並更新儀表板指標。</span></div></div>}
          </section>
        </div>
      </div>
    </main>
  )
}
