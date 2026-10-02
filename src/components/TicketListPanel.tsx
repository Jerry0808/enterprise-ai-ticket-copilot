import { Check, Inbox, Plus, Search, X } from 'lucide-react'
import type { Ticket } from '../types/ticket'
import { PriorityBadge } from './TicketBadges'

export type TicketFilter = 'All' | 'Open' | 'Resolved' | 'High'

interface Props {
  tickets: Ticket[]
  selectedId?: string
  search: string
  filter: TicketFilter
  onSearch: (value: string) => void
  onFilter: (value: TicketFilter) => void
  onSelect: (ticket: Ticket) => void
  onCreate: () => void
  isLoading: boolean
  loadError: string
  onRetry: () => void
}

const relativeTime = (value: string) => {
  const minutes = Math.max(0, Math.floor((Date.now() - new Date(value).getTime()) / 60000))
  if (minutes < 1) return '剛剛'
  if (minutes < 60) return `${minutes} 分鐘前`
  if (minutes < 1440) return `${Math.floor(minutes / 60)} 小時前`
  return `${Math.floor(minutes / 1440)} 天前`
}

export function TicketListPanel({ tickets, selectedId, search, filter, onSearch, onFilter, onSelect, onCreate, isLoading, loadError, onRetry }: Props) {
  const matchesFilter = (ticket: Ticket, value: TicketFilter) => value === 'All' || (value === 'High' ? ticket.priority === 'High' && ticket.status === 'Open' : ticket.status === value)
  const visible = tickets.filter((ticket) => matchesFilter(ticket, filter) && `${ticket.id} ${ticket.customerName} ${ticket.subject}`.toLowerCase().includes(search.toLowerCase()))
  return <aside id="ticket-queue" className="ticket-queue" aria-label="工單佇列">
    <header className="queue-header"><div><h2>工單</h2><span className="queue-subtitle">最新優先 · {tickets.length} 筆工單</span></div><button className="queue-create" onClick={onCreate} aria-label="建立工單" title="建立工單"><Plus size={18} /></button></header>
    <div className="queue-search"><Search size={16} aria-hidden="true" /><input value={search} onChange={(event) => onSearch(event.target.value)} placeholder="搜尋工單、客戶或主旨" aria-label="搜尋工單" />{search && <button className="icon-button small" aria-label="清除搜尋" onClick={() => onSearch('')}><X size={14} /></button>}</div>
    <div className="queue-filters" aria-label="工單篩選">{([['All', '全部'], ['Open', '待處理'], ['High', '高優先'], ['Resolved', '已結案']] as const).map(([value, label]) => <button key={value} aria-pressed={filter === value} className={filter === value ? 'active' : ''} onClick={() => onFilter(value)}>{label}<span>{tickets.filter((ticket) => matchesFilter(ticket, value)).length}</span></button>)}</div>
    <div className="queue-list" aria-busy={isLoading}>
      {isLoading ? <div className="queue-skeleton" role="status"><span className="sr-only">正在載入工單列表</span>{[0, 1, 2, 3].map((index) => <div className="skeleton-item" key={index} aria-hidden="true"><i /><i /><i /></div>)}</div> : loadError ? <div className="queue-empty" role="alert"><Inbox size={24} /><strong>無法載入工單</strong><span>{loadError}</span><button className="button secondary" onClick={onRetry}>重新載入</button></div> : visible.map((ticket) => <button key={ticket.id} className={`queue-item ${selectedId === ticket.id ? 'active' : ''}`} aria-current={selectedId === ticket.id ? 'true' : undefined} onClick={() => onSelect(ticket)}>
        <strong className="queue-title" title={ticket.subject}>{ticket.subject}</strong>
        <span className="queue-customer">{ticket.customerName || '未提供姓名'} <span aria-hidden="true">·</span> {ticket.channel}</span>
        <span className="queue-item-bottom"><span className="queue-id-time">{ticket.id} <span aria-hidden="true">·</span> <time dateTime={ticket.createdAt} title={new Date(ticket.createdAt).toLocaleString('zh-TW')}>{relativeTime(ticket.createdAt)}</time></span><span className="queue-indicators">{ticket.status === 'Resolved' && <span className="queue-resolved" title="已結案"><Check size={12} aria-hidden="true" /><span className="sr-only">已結案</span></span>}<PriorityBadge priority={ticket.priority} /></span></span>
      </button>)}
      {!isLoading && !loadError && !visible.length && <div className="queue-empty"><Search size={24} /><strong>{tickets.length ? '沒有符合的工單' : '目前沒有工單'}</strong><span>{tickets.length ? '調整搜尋或篩選條件。' : '建立第一張工單，開始處理客戶問題。'}</span>{tickets.length ? <button className="text-button" onClick={() => { onSearch(''); onFilter('All') }}>清除搜尋與篩選</button> : <button className="button secondary" onClick={onCreate}>建立工單</button>}</div>}
    </div>
    <div className="queue-footnote">{visible.length} 筆符合條件 <span>依建立時間排序</span></div>
  </aside>
}
