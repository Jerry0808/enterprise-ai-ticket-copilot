import { ArrowRight, Plus } from 'lucide-react'
import type { Ticket } from '../types/ticket'
import { needsReview, operationalSummary, relativeTime, workQueue } from '../utils/operationalPresentation'
import { DataNotice, DataScope, ProductPage, type DataState } from './ProductPage'

export function DashboardPage({ tickets, onOpen, onTickets, onCreate, ...state }: DataState & { tickets: Ticket[]; onOpen: (ticket: Ticket) => void; onTickets: () => void; onCreate: () => void }) {
  const summary = operationalSummary(tickets)
  const available = !state.isLoading && !state.loadError
  return <ProductPage eyebrow="客服營運" title="客服營運總覽" description="掌握待處理案件、人工核對進度與近期工單狀態。" action={<button className="button secondary" onClick={onCreate}><Plus size={16} />建立工單</button>}>
    <DataNotice {...state} />
    <DataScope />
    <section className="work-metrics" aria-label="目前工單工作狀態">{[
      ['待人工核對', summary.review, '已有 AI 草稿，尚未結案'],
      ['待處理工單', summary.open, '尚未結案，包含待核對案件'],
      ['已結案', summary.resolved, '累計已結案，非今日完成'],
      ['近 7 日新案', summary.recent, '依建立日期計算，含今天'],
    ].map(([label, value, note]) => <article key={label}><span>{label}</span><strong>{available ? value : '—'}</strong><small>{note}</small></article>)}</section>
    <section className="product-panel"><div className="panel-heading"><div><h2>需要人工處理</h2><p>先核對已有草稿的案件，再處理新進工單。</p></div><button className="text-button" onClick={onTickets}>全部工單 <ArrowRight size={15} /></button></div>
      {available && workQueue(tickets).slice(0, 6).map(ticket => <button className="work-row" key={ticket.id} onClick={() => onOpen(ticket)}><div><strong>{ticket.subject}</strong><span>{ticket.id} · {ticket.channel} · {relativeTime(ticket.createdAt)}</span></div><span className="work-state">{needsReview(ticket) ? '草稿已產生 · 等待人工核對' : '新進／待處理'}</span><ArrowRight size={16} aria-hidden="true" /></button>)}
      {available && !summary.open && <div className="product-empty"><h3>目前沒有等待人工處理的案件</h3><p>新進案件會顯示在這裡，也可以查看已結案工單。</p></div>}
      <p className="panel-footnote">所有未結案工單 · 人工核對提示不代表正式核准。</p>
    </section>
  </ProductPage>
}
