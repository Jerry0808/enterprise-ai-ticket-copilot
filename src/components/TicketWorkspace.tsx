import { useMemo, useState } from 'react'
import {
  BookOpen, Bot, Check, CheckCircle2, ChevronRight, Clock3, FileText, Filter,
  Inbox, Mail, MessageSquareText, PencilLine, Plus, Save, Search, ShieldCheck,
  Sparkles, UserRound,
} from 'lucide-react'
import type { Ticket } from '../types/ticket'

type TicketFilter = 'All' | 'Open' | 'Resolved' | 'High'

interface Props {
  tickets: Ticket[]
  selectedTicket?: Ticket
  search: string
  statusFilter: TicketFilter
  onSearchChange: (value: string) => void
  onFilterChange: (value: TicketFilter) => void
  onSelectTicket: (ticketId: string) => void
  onCreate: () => void
  onResolve: (ticketId: string, finalResponse: string) => void
}

const dateFormatter = new Intl.DateTimeFormat('zh-TW', {
  month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit',
})

function getHandlingSteps(ticket: Ticket): string[] {
  const knowledgeStep = ticket.relevantKnowledge[0]
    ? `依照「${ticket.relevantKnowledge[0].title}」確認必要資訊。`
    : '確認客戶提供的情境與必要資訊。'

  return [
    `先確認 ${ticket.customerName} 的問題細節與影響範圍。`,
    knowledgeStep,
    '人工檢查並調整回覆內容，確認後再核准結案。',
  ]
}

export function TicketWorkspace({
  tickets, selectedTicket, search, statusFilter, onSearchChange, onFilterChange,
  onSelectTicket, onCreate, onResolve,
}: Props) {
  const [drafts, setDrafts] = useState<Record<string, string>>({})
  const [savedTicketId, setSavedTicketId] = useState<string | null>(null)
  const [activeComposerTab, setActiveComposerTab] = useState<'reply' | 'note'>('reply')
  const [internalNotes, setInternalNotes] = useState<Record<string, string>>({})

  const queueTickets = useMemo(() => tickets.filter((ticket) => {
    const matchesSearch = `${ticket.id} ${ticket.customerName} ${ticket.subject}`.toLowerCase().includes(search.toLowerCase())
    const matchesFilter = statusFilter === 'All'
      || (statusFilter === 'High' ? ticket.priority === 'High' && ticket.status === 'Open' : ticket.status === statusFilter)
    return matchesSearch && matchesFilter
  }), [tickets, search, statusFilter])

  const setFilter = (filter: TicketFilter) => {
    onFilterChange(filter)
    const firstMatch = tickets.find((ticket) => filter === 'All'
      || (filter === 'High' ? ticket.priority === 'High' && ticket.status === 'Open' : ticket.status === filter))
    if (firstMatch) onSelectTicket(firstMatch.id)
  }

  if (!selectedTicket) {
    return <main className="agent-workspace-empty"><Inbox size={30} /><h1>目前沒有工單</h1><p>建立第一筆工單以開始客服處理流程。</p><button className="button primary" onClick={onCreate}><Plus size={17} />建立工單</button></main>
  }

  const draft = drafts[selectedTicket.id] ?? (selectedTicket.finalResponse || selectedTicket.aiSuggestedReply)
  const hasChanged = draft.trim() !== selectedTicket.aiSuggestedReply.trim()
  const isSaved = savedTicketId === selectedTicket.id
  const handlingSteps = getHandlingSteps(selectedTicket)
  const counts = {
    All: tickets.length,
    Open: tickets.filter((ticket) => ticket.status === 'Open').length,
    High: tickets.filter((ticket) => ticket.status === 'Open' && ticket.priority === 'High').length,
    Resolved: tickets.filter((ticket) => ticket.status === 'Resolved').length,
  }

  const resolve = () => {
    if (!draft.trim()) return
    onResolve(selectedTicket.id, draft.trim())
    setSavedTicketId(selectedTicket.id)
  }

  return (
    <main className="agent-workspace">
      <aside className="ticket-queue" aria-label="工單佇列">
        <header className="queue-header">
          <div><span className="queue-kicker">AGENT QUEUE</span><h1>工單</h1></div>
          <button className="queue-create" onClick={onCreate} aria-label="建立工單"><Plus size={18} /></button>
        </header>

        <div className="queue-search">
          <Search size={16} />
          <input value={search} onChange={(event) => onSearchChange(event.target.value)} placeholder="搜尋工單、客戶或主旨" aria-label="搜尋工單" />
          <Filter size={14} />
        </div>

        <div className="queue-filters" aria-label="工單篩選">
          {([['All', '全部'], ['Open', '待處理'], ['High', '高優先'], ['Resolved', '已解決']] as const).map(([filter, label]) => (
            <button key={filter} className={statusFilter === filter ? 'active' : ''} onClick={() => setFilter(filter)}>
              {label}<span>{counts[filter]}</span>
            </button>
          ))}
        </div>

        <div className="queue-list">
          {queueTickets.map((ticket) => (
            <button key={ticket.id} className={ticket.id === selectedTicket.id ? 'queue-item active' : 'queue-item'} onClick={() => onSelectTicket(ticket.id)}>
              <div className="queue-item-top"><strong>{ticket.subject}</strong><time>{dateFormatter.format(new Date(ticket.createdAt))}</time></div>
              <span className="queue-customer">{ticket.customerName}</span>
              <div className="queue-item-bottom"><span>{ticket.id}</span><span className={`queue-priority ${ticket.priority.toLowerCase()}`}><i />{ticket.priority}</span></div>
            </button>
          ))}
          {!queueTickets.length && <div className="queue-empty"><Search size={22} /><strong>沒有符合的工單</strong><span>調整搜尋或篩選條件。</span></div>}
        </div>
      </aside>

      <section className="human-work-area">
        <header className="work-header">
          <div className="work-title-row">
            <div><span className="ticket-reference">{selectedTicket.id}</span><h1>{selectedTicket.subject}</h1></div>
            <span className={`workspace-status ${selectedTicket.status.toLowerCase()}`}>{selectedTicket.status === 'Open' ? <Clock3 size={14} /> : <CheckCircle2 size={14} />}{selectedTicket.status === 'Open' ? '待處理' : '已解決'}</span>
          </div>
          <div className="work-metadata">
            <span><UserRound size={15} /><small>客戶</small><strong>{selectedTicket.customerName}</strong></span>
            <span><Mail size={15} /><small>來源</small><strong>{selectedTicket.channel}</strong></span>
            <span><Clock3 size={15} /><small>收到時間</small><strong>{dateFormatter.format(new Date(selectedTicket.createdAt))}</strong></span>
          </div>
        </header>

        <div className="work-scroll">
          <section className="customer-message">
            <div className="section-heading"><div><MessageSquareText size={17} /><h2>原始客戶訊息</h2></div><span>未經修改的來源內容</span></div>
            <article className="message-body">
              <div className="customer-avatar">{selectedTicket.customerName.slice(0, 1)}</div>
              <div><div className="message-sender"><strong>{selectedTicket.customerName}</strong><time>{dateFormatter.format(new Date(selectedTicket.createdAt))}</time></div><p>{selectedTicket.message}</p></div>
            </article>
          </section>

          <section className="reply-workspace">
            <div className="composer-tabs">
              <button className={activeComposerTab === 'reply' ? 'active' : ''} onClick={() => setActiveComposerTab('reply')}>回覆</button>
              <button className={activeComposerTab === 'note' ? 'active' : ''} onClick={() => setActiveComposerTab('note')}>內部備註</button>
            </div>

            {activeComposerTab === 'reply' ? <>
              <div className="ai-draft-banner"><Sparkles size={15} /><span><strong>AI 草稿已載入</strong>，請在核准前檢查並視需要編輯。</span></div>
              <div className="editor-shell">
                <div className="editor-toolbar" aria-hidden="true"><strong>B</strong><em>I</em><span>U</span><i /><span>≡</span><span>↗</span></div>
                <label className="sr-only" htmlFor="agent-reply">AI 建議回覆</label>
                <textarea id="agent-reply" value={draft} onChange={(event) => { setDrafts((current) => ({ ...current, [selectedTicket.id]: event.target.value })); setSavedTicketId(null) }} readOnly={selectedTicket.status === 'Resolved'} />
              </div>
              <footer className="composer-footer">
                <div className="review-notice"><ShieldCheck size={18} /><div><strong>需要人工確認後送出</strong><span>AI 僅建立草稿，系統不會自動聯絡客戶。</span></div></div>
                <div className="composer-actions">
                  {selectedTicket.status === 'Open' && <button className="button secondary save-draft" onClick={() => setSavedTicketId(selectedTicket.id)}><Save size={16} />{isSaved ? '草稿已儲存' : '儲存草稿'}</button>}
                  {selectedTicket.status === 'Open' ? <button className="button primary approve-button" disabled={!draft.trim()} onClick={resolve}><Check size={17} />核准並解決</button> : <span className="resolved-confirmation"><CheckCircle2 size={17} />已由人工核准</span>}
                </div>
              </footer>
              <div className={hasChanged || selectedTicket.wasHumanEdited ? 'edit-state changed' : 'edit-state'}><PencilLine size={13} />{hasChanged || selectedTicket.wasHumanEdited ? '已偵測到人工修改' : '目前使用原始 AI 草稿'}</div>
            </> : <div className="note-composer"><label htmlFor="internal-note">僅供客服團隊查看</label><textarea id="internal-note" value={internalNotes[selectedTicket.id] || ''} onChange={(event) => setInternalNotes((current) => ({ ...current, [selectedTicket.id]: event.target.value }))} placeholder="新增處理紀錄或交接資訊…" /><small>內部備註目前只保留於此工作階段。</small></div>}
          </section>
        </div>
      </section>

      <aside className="copilot-panel" aria-label="AI Copilot">
        <header className="copilot-header"><div><Bot size={19} /><h2>AI Copilot</h2></div><span><i />分析完成</span></header>
        <div className="copilot-scroll">
          <section className="copilot-card analysis-card">
            <div className="copilot-card-title"><div><Sparkles size={16} /><h3>AI 分析</h3></div><span>Mock</span></div>
            <dl className="analysis-list">
              <div><dt>分類</dt><dd>{selectedTicket.category}</dd></div>
              <div><dt>優先級</dt><dd><span className={`queue-priority ${selectedTicket.priority.toLowerCase()}`}><i />{selectedTicket.priority}</span></dd></div>
              <div className="summary-row"><dt>摘要 / 意圖</dt><dd>{selectedTicket.aiSummary || 'AI 分析暫時無法取得，請人工閱讀原始訊息。'}</dd></div>
            </dl>
            <div className="explainable-note"><Bot size={15} /><span>此結果來自可重現的 mock 規則，不代表真實模型信心。</span></div>
          </section>

          <section className="copilot-card knowledge-section">
            <div className="copilot-card-title"><div><BookOpen size={16} /><h3>相關知識</h3></div><span>{selectedTicket.relevantKnowledge.length} 筆</span></div>
            {selectedTicket.relevantKnowledge.length ? selectedTicket.relevantKnowledge.map((entry) => (
              <article className="copilot-knowledge" key={entry.id}>
                <div className="knowledge-meta"><span>{entry.id}</span><ChevronRight size={14} /></div>
                <strong>{entry.title}</strong>
                <p>{entry.content}</p>
              </article>
            )) : <div className="copilot-empty"><FileText size={18} />目前沒有相符的知識內容。</div>}
          </section>

          <section className="copilot-card handling-card">
            <div className="copilot-card-title"><div><FileText size={16} /><h3>建議處理方式</h3></div></div>
            <ol>{handlingSteps.map((step, index) => <li key={step}><span>{index + 1}</span><p>{step}</p></li>)}</ol>
          </section>
        </div>
      </aside>
    </main>
  )
}
