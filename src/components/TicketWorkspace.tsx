import { useMemo, useState } from 'react'
import {
  Bold, BookOpen, Bot, Building2, CheckCircle2, ChevronRight, Clock3, FileText,
  Filter, Inbox, Italic, Link, List, ListOrdered, Mail, MoreHorizontal, PencilLine,
  Plus, RotateCcw, Save, Search, Send, ShieldCheck, Sparkles, Underline, UserRound,
} from 'lucide-react'
import type { Ticket } from '../types/ticket'
import { retrieveKnowledge } from '../services/knowledgeService'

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

function getHandlingSteps(ticket: Ticket): Array<{ title: string; detail: string }> {
  if (ticket.category === 'Account') return [
    { title: '確認帳號是否暫時鎖定', detail: '請客戶等待數分鐘後再次登入。' },
    { title: '若問題持續，協助重設密碼', detail: `依 ${ticket.relevantKnowledge[0]?.id || '知識庫'} 步驟協助處理。` },
    { title: '仍無法解決則升級處理', detail: '必要時轉交技術團隊進一步調查。' },
  ]
  if (ticket.category === 'Payment') return [
    { title: '確認付款資訊與方式', detail: '請客戶檢查卡片資訊，稍後再次嘗試。' },
    { title: '蒐集畫面錯誤訊息', detail: '記錄錯誤內容與發生時間，避免蒐集敏感卡片資料。' },
    { title: '交由付款支援處理', detail: '若問題持續，轉交付款系統支援人員。' },
  ]
  return [
    { title: '確認問題與影響範圍', detail: `先釐清 ${ticket.customerName} 提供的情境與必要資訊。` },
    { title: '依相關知識進行排查', detail: ticket.relevantKnowledge[0] ? `參考 ${ticket.relevantKnowledge[0].id} 的處理原則。` : '依既有客服流程確認下一步。' },
    { title: '人工確認後回覆客戶', detail: '檢查 AI 草稿內容，由客服人員決定是否送出。' },
  ]
}

function formatRelativeTime(value: string): string {
  const elapsedMinutes = Math.max(0, Math.floor((Date.now() - new Date(value).getTime()) / 60000))
  if (elapsedMinutes < 1) return '剛剛'
  if (elapsedMinutes < 60) return `${elapsedMinutes} 分鐘前`
  if (elapsedMinutes < 1440) return `${Math.floor(elapsedMinutes / 60)} 小時前`
  return `${Math.floor(elapsedMinutes / 1440)} 天前`
}

function getCategoryLabel(category: Ticket['category']): string {
  return category === 'Account' ? 'Account Access' : category
}

function getRationale(ticket: Ticket): string {
  if (ticket.category === 'Account' && ticket.priority === 'High') return '多次登入失敗且客戶有明確時間壓力，建議優先處理。'
  if (ticket.category === 'Payment' && ticket.priority === 'High') return '付款已重複失敗且客戶表示緊急，建議優先排查。'
  return '依客戶描述、問題類型與影響範圍提供處理建議。'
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
  const displayKnowledge = (() => {
    try {
      const merged = [...selectedTicket.relevantKnowledge, ...retrieveKnowledge(selectedTicket.category)]
      return merged.filter((entry, index) => merged.findIndex((candidate) => candidate.id === entry.id) === index).slice(0, 2)
    } catch {
      return selectedTicket.relevantKnowledge
    }
  })()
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
          <div><h1>工單</h1><span className="queue-subtitle">客服工作佇列</span></div>
          <button className="queue-create" onClick={onCreate} aria-label="建立工單"><Plus size={18} /></button>
        </header>

        <div className="queue-search">
          <Search size={16} />
          <input value={search} onChange={(event) => onSearchChange(event.target.value)} placeholder="搜尋工單、客戶或主旨…" aria-label="搜尋工單" />
          <button aria-label="篩選工單"><Filter size={15} /></button>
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
              <div className="queue-item-top"><strong>{ticket.subject}</strong><time>{formatRelativeTime(ticket.createdAt)}</time></div>
              <span className="queue-customer">{ticket.customerName} · {ticket.channel}</span>
              <div className="queue-item-bottom"><span>{ticket.id}</span><span className={`queue-priority ${ticket.priority.toLowerCase()}`}><i />{ticket.priority}</span></div>
            </button>
          ))}
          {!queueTickets.length && <div className="queue-empty"><Search size={22} /><strong>沒有符合的工單</strong><span>調整搜尋或篩選條件。</span></div>}
        </div>
      </aside>

      <section className="human-work-area">
        <header className="work-header">
          <div className="work-title-row">
            <div><h1>{selectedTicket.subject}</h1><span className="ticket-reference">#{selectedTicket.id}</span></div>
            <button className="icon-button" aria-label="更多工單操作"><MoreHorizontal size={19} /></button>
          </div>
          <div className="work-metadata">
            <span><UserRound size={15} /><small>客戶</small><strong>{selectedTicket.customerName}</strong></span>
            <span><Building2 size={15} /><small>公司</small><strong>未提供</strong></span>
            <span><Mail size={15} /><small>來源</small><strong>{selectedTicket.channel}</strong></span>
            <span><Clock3 size={15} /><small>收到時間</small><strong>{formatRelativeTime(selectedTicket.createdAt)}</strong></span>
            <span><ShieldCheck size={15} /><small>狀態</small><strong className={`metadata-status ${selectedTicket.status.toLowerCase()}`}>{selectedTicket.status === 'Open' ? '待人工確認' : '已解決'}</strong></span>
          </div>
        </header>

        <div className="work-scroll">
          <section className="customer-message">
            <article className="message-body">
              <div className="customer-avatar">{selectedTicket.customerName.slice(0, 1)}</div>
              <div><div className="message-sender"><div><strong>{selectedTicket.customerName}</strong><span>寄給 支援團隊</span></div><div><time>{dateFormatter.format(new Date(selectedTicket.createdAt))}</time><button className="icon-button small" aria-label="更多訊息操作"><MoreHorizontal size={16} /></button></div></div><p>{selectedTicket.message}</p></div>
            </article>
          </section>

          <section className="reply-workspace">
            <div className="composer-tabs">
              <button className={activeComposerTab === 'reply' ? 'active' : ''} onClick={() => setActiveComposerTab('reply')}>回覆</button>
              <button className={activeComposerTab === 'note' ? 'active' : ''} onClick={() => setActiveComposerTab('note')}>內部備註</button>
            </div>

            {activeComposerTab === 'reply' ? <>
              <div className="ai-draft-banner"><div><Sparkles size={15} /><span><strong>AI 草稿已載入</strong>，可自由編輯</span></div><button onClick={() => { setDrafts((current) => ({ ...current, [selectedTicket.id]: selectedTicket.aiSuggestedReply })); setSavedTicketId(null) }}><RotateCcw size={14} />重新生成</button></div>
              <div className="editor-shell">
                <div className="editor-toolbar" aria-label="文字格式工具"><button aria-label="粗體"><Bold size={16} /></button><button aria-label="斜體"><Italic size={16} /></button><button aria-label="底線"><Underline size={16} /></button><i /><button aria-label="項目清單"><List size={16} /></button><button aria-label="編號清單"><ListOrdered size={16} /></button><button aria-label="插入連結"><Link size={16} /></button></div>
                <label className="sr-only" htmlFor="agent-reply">AI 建議回覆</label>
                <textarea id="agent-reply" value={draft} onChange={(event) => { setDrafts((current) => ({ ...current, [selectedTicket.id]: event.target.value })); setSavedTicketId(null) }} readOnly={selectedTicket.status === 'Resolved'} />
              </div>
              <footer className="composer-footer">
                <div className="review-notice"><ShieldCheck size={19} /><div><strong>需人工確認後送出</strong><span>AI 建議僅供參考，需由客服人員確認內容；系統不會自動發送給客戶。</span></div></div>
                <div className="composer-actions">
                  {selectedTicket.status === 'Open' && <button className="button secondary save-draft" onClick={() => setSavedTicketId(selectedTicket.id)}><Save size={16} />{isSaved ? '草稿已儲存' : '儲存草稿'}</button>}
                  {selectedTicket.status === 'Open' ? <button className="button primary approve-button" disabled={!draft.trim()} onClick={resolve}><Send size={17} />確認並送出</button> : <span className="resolved-confirmation"><CheckCircle2 size={17} />已由人工確認並送出</span>}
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
            <div className="copilot-card-title"><div><Sparkles size={16} /><h3>AI 分析</h3></div><button className="text-action">修改分析</button></div>
            <dl className="analysis-list">
              <div><dt>分類</dt><dd>{getCategoryLabel(selectedTicket.category)}</dd></div>
              <div><dt>優先級</dt><dd><span className={`queue-priority ${selectedTicket.priority.toLowerCase()}`}><i />{selectedTicket.priority}</span></dd></div>
              <div className="summary-row"><dt>意圖</dt><dd>{selectedTicket.aiSummary || 'AI 分析暫時無法取得，請人工閱讀原始訊息。'}</dd></div>
            </dl>
            <div className="explainable-note"><Bot size={15} /><span>{getRationale(selectedTicket)}</span></div>
          </section>

          <section className="copilot-card knowledge-section">
            <div className="copilot-card-title"><div><BookOpen size={16} /><h3>相關知識</h3></div><button className="text-action">查看更多 <ChevronRight size={13} /></button></div>
            {displayKnowledge.length ? displayKnowledge.map((entry) => (
              <article className="copilot-knowledge" key={entry.id}>
                <div className="knowledge-meta"><span>{entry.id}</span><span className="relevance-label">{entry === displayKnowledge[0] ? '高度相關' : '相關'}</span></div>
                <strong>{entry.title}</strong>
                <p>{entry.content}</p>
              </article>
            )) : <div className="copilot-empty"><FileText size={18} />目前沒有相符的知識內容。</div>}
          </section>

          <section className="copilot-card handling-card">
            <div className="copilot-card-title"><div><FileText size={16} /><h3>建議處理方式</h3></div></div>
            <ol>{handlingSteps.map((step, index) => <li key={step.title}><span>{index + 1}</span><div><strong>{step.title}</strong><p>{step.detail}</p></div></li>)}</ol>
          </section>
        </div>
      </aside>
    </main>
  )
}
