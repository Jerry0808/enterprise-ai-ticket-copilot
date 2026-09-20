import { useEffect, useMemo, useState } from 'react'
import { BarChart3, BookOpen, Bot, CheckCircle2, ChevronDown, ChevronRight, CircleHelp, Clock3, Headphones, Inbox, LayoutDashboard, Menu, Plus, Search, Settings, Ticket as TicketIcon, Users, X } from 'lucide-react'
import { CreateTicketModal } from './components/CreateTicketModal'
import { TicketWorkspace } from './components/TicketWorkspace'
import { normalizeChannelInput } from './services/channelAdapterService'
import { fetchKnowledge } from './services/knowledgeService'
import {
  analyzeTicketApi,
  createTicketApi,
  generateSuggestedReplyApi,
  linkTicketKnowledgeApi,
  loadTickets,
  updateTicketApi,
} from './services/ticketService'
import type { Ticket, TicketInput } from './types/ticket'

type View = 'dashboard' | 'tickets' | 'customers' | 'knowledge' | 'analytics'

const navItems = [
  { id: 'dashboard', label: '儀表板', icon: LayoutDashboard },
  { id: 'tickets', label: '工單', icon: TicketIcon },
  { id: 'customers', label: '客戶', icon: Users },
  { id: 'knowledge', label: '知識庫', icon: BookOpen },
  { id: 'analytics', label: '分析', icon: BarChart3 },
] as const

const channelLabels: Record<Ticket['channel'], string> = { Phone: 'Phone', Email: 'Email', 'Web Form': 'Web Form', 'Live Chat': 'Live Chat', Social: 'Social', 'App Message': 'App' }

function App() {
  const [tickets, setTickets] = useState<Ticket[]>([])
  const [view, setView] = useState<View>('dashboard')
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [showCreate, setShowCreate] = useState(false)
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState<'All' | Ticket['status'] | 'High'>('All')
  const [sidebarOpen, setSidebarOpen] = useState(false)
  useEffect(() => {
  let cancelled = false

  const fetchTickets = async () => {
    try {
      const loadedTickets = await loadTickets()

      console.log('React loadedTickets:', loadedTickets)

      if (!cancelled) {
        setTickets(loadedTickets)
      }
    } catch (error) {
      console.error('Failed to load tickets:', error)
    }
  }

  void fetchTickets()

  return () => {
    cancelled = true
  }
}, [])

  const selectedTicket = tickets.find((ticket) => ticket.id === selectedId)
  const filteredTickets = useMemo(() => tickets.filter((ticket) => {
    const matchesSearch = `${ticket.id} ${ticket.customerName} ${ticket.subject}`.toLowerCase().includes(search.toLowerCase())
    const matchesFilter = statusFilter === 'All' || (statusFilter === 'High' ? ticket.priority === 'High' && ticket.status === 'Open' : ticket.status === statusFilter)
    return matchesSearch && matchesFilter
  }), [tickets, search, statusFilter])

  const metrics = useMemo(() => {
    const open = tickets.filter((ticket) => ticket.status === 'Open').length
    const high = tickets.filter((ticket) => ticket.status === 'Open' && ticket.priority === 'High').length
    const resolvedTickets = tickets.filter((ticket) => ticket.status === 'Resolved')
    const adoption = resolvedTickets.length ? Math.round((resolvedTickets.filter((ticket) => ticket.usedAiSuggestion).length / resolvedTickets.length) * 100) : 0
    return { open, high, resolved: resolvedTickets.length, adoption }
  }, [tickets])

const createTicket = async (rawInput: TicketInput) => {
  const input = normalizeChannelInput(
    rawInput.channel,
    rawInput
  )

  // 1. 先建立 Ticket，取得 Backend 正式 ID
  const savedTicket = await createTicketApi({
    customer_name: input.customerName,
    customer_email: input.customerEmail,

    subject: input.subject,
    description: input.message,
    channel: input.channel.toLowerCase(),

    category: 'Other',
    priority: 'medium',
    status: 'open',

    ai_summary:
      'AI 分析暫時無法取得，請人工閱讀原始訊息。',
    ai_suggested_reply: '',

    final_response: '',
    was_human_edited: false,
    used_ai_suggestion: false,
  })

  // 2. Real AI Analysis
  let analyzedTicket = savedTicket

  try {
    analyzedTicket =
      await analyzeTicketApi(savedTicket.id)
  } catch (error) {
    console.error(
      'Failed to analyze ticket:',
      error
    )
  }

  // 3. 根據 AI Category Retrieval Knowledge
  let relevantKnowledge:
    Ticket['relevantKnowledge'] = []

  try {
    relevantKnowledge =
      await fetchKnowledge(analyzedTicket.category)
  } catch (error) {
    console.error(
      'Failed to retrieve knowledge:',
      error
    )
  }

  // 4. 把 Knowledge 與 Ticket 建立 relation
  let knowledgeLinked = false

  if (relevantKnowledge.length > 0) {
    try {
      await linkTicketKnowledgeApi(
        analyzedTicket.id,
        relevantKnowledge.map(
          (entry) => entry.id
        )
      )

      knowledgeLinked = true
    } catch (error) {
      console.error(
        'Failed to link ticket knowledge:',
        error
      )
    }
  }

  // 5. 只有真的有 linked Knowledge，
  //    才要求 Gemini 產生 Grounded Reply
  let replyTicket = analyzedTicket

  if (knowledgeLinked) {
    try {
      replyTicket =
        await generateSuggestedReplyApi(
          analyzedTicket.id
        )
    } catch (error) {
      console.error(
        'Failed to generate suggested reply:',
        error
      )
    }
  }

  // 6. 合併 API Ticket + Knowledge
  const ticket: Ticket = {
    ...replyTicket,
    relevantKnowledge,
  }

  // 7. 更新 React UI
  setTickets((current) => [
    ticket,
    ...current,
  ])

  setSelectedId(ticket.id)
  setView('tickets')
  setShowCreate(false)
}
const resolveTicket = async (
  ticketId: string,
  finalResponse: string
) => {
  const ticket = tickets.find(
    (ticket) => ticket.id === ticketId
  )

  if (!ticket) return

  const wasHumanEdited =
    finalResponse.trim() !== ticket.aiSuggestedReply.trim()

  await updateTicketApi(ticketId, {
    status: 'resolved',
    final_response: finalResponse,
    was_human_edited: wasHumanEdited,
    used_ai_suggestion: true,
  })

  setTickets((current) =>
    current.map((ticket) =>
      ticket.id === ticketId
        ? {
            ...ticket,
            status: 'Resolved',
            finalResponse,
            wasHumanEdited,
            usedAiSuggestion: true,
          }
        : ticket
    )
  )
}

  const navigate = (nextView: View) => {
    setView(nextView)
    setSelectedId(nextView === 'tickets' ? tickets[0]?.id || null : null)
    setSidebarOpen(false)
  }

  return (
    <AppShell view={view} navigate={navigate} sidebarOpen={sidebarOpen} setSidebarOpen={setSidebarOpen}>
      {view === 'tickets' ? (
        <TicketWorkspace
          tickets={tickets}
          selectedTicket={selectedTicket || filteredTickets[0] || tickets[0]}
          search={search}
          statusFilter={statusFilter}
          onSearchChange={setSearch}
          onFilterChange={setStatusFilter}
          onSelectTicket={setSelectedId}
          onCreate={() => setShowCreate(true)}
          onResolve={resolveTicket}
        />
      ) : view === 'dashboard' ? (
        <main className="main-page">
          <header className="page-header">
            <div><p className="eyebrow">SERVICE OPERATIONS</p><h1>客服營運總覽</h1><p>掌握待處理案件，讓 AI 輔助每一次客服決策。</p></div>
            <button className="button primary create-button" onClick={() => setShowCreate(true)}><Plus size={18} />建立工單</button>
          </header>

          <>
            <section className="metrics-grid">
              <MetricCard label="待處理工單" value={metrics.open} note="需要客服回覆" icon={<Inbox size={20} />} tone="blue" />
              <MetricCard label="高優先案件" value={metrics.high} note="待處理且為 High" icon={<Clock3 size={20} />} tone="red" />
              <MetricCard label="已結案" value={metrics.resolved} note="所有已核准回覆" icon={<CheckCircle2 size={20} />} tone="green" />
              <MetricCard label="AI 採用率" value={`${metrics.adoption}%`} note="使用 AI 草稿的已結案件" icon={<Bot size={20} />} tone="purple" />
            </section>
            <section className="workflow-strip"><div className="workflow-copy"><span className="pulse-dot" /><div><strong>AI Copilot 工作流程已就緒</strong><p>Channel → 統一 Ticket → AI 分析 → 人工核准</p></div></div><div className="workflow-tags"><span>6 Channels</span><ChevronRight size={15} /><span>1 Workflow</span></div></section>
          </>

          <section className="tickets-panel">
            <div className="tickets-header"><div><h2>最近工單</h2><p>{tickets.length} 筆工單 · 依建立時間排序</p></div><button className="text-button" onClick={() => navigate('tickets')}>查看全部 <ChevronRight size={16} /></button></div>
            <div className="ticket-tools"><div className="search-box"><Search size={17} /><input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="搜尋編號、客戶或主旨" /></div><div className="filter-tabs">{(['All', 'Open', 'Resolved'] as const).map((status) => <button key={status} className={statusFilter === status ? 'active' : ''} onClick={() => setStatusFilter(status)}>{status === 'All' ? '全部' : status}</button>)}</div></div>
            <div className="table-wrap">
              <table><thead><tr><th>工單</th><th>客戶</th><th>來源</th><th>分類</th><th>優先級</th><th>狀態</th><th>建立時間</th><th /></tr></thead>
                <tbody>{filteredTickets.slice(0, 6).map((ticket) => <tr key={ticket.id} onClick={() => { setSelectedId(ticket.id); setView('tickets') }}><td><strong>{ticket.id}</strong><span className="subject-cell">{ticket.subject}</span></td><td>{ticket.customerName}</td><td><span className="channel-chip">{channelLabels[ticket.channel]}</span></td><td>{ticket.category}</td><td><span className={`priority-dot ${ticket.priority.toLowerCase()}`} />{ticket.priority}</td><td><span className={`status-pill ${ticket.status.toLowerCase()}`}>{ticket.status}</span></td><td>{new Intl.DateTimeFormat('zh-TW', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }).format(new Date(ticket.createdAt))}</td><td><ChevronRight size={18} /></td></tr>)}</tbody>
              </table>
              {!filteredTickets.length && <div className="empty-list"><Search size={26} /><strong>找不到符合的工單</strong><span>請調整搜尋文字或狀態篩選。</span></div>}
            </div>
          </section>
        </main>
      ) : <Placeholder view={view} />}
      {showCreate && <CreateTicketModal onClose={() => setShowCreate(false)} onCreate={createTicket} />}
    </AppShell>
  )
}

function AppShell({ children, view, navigate, sidebarOpen, setSidebarOpen }: { children: React.ReactNode; view: View; navigate: (view: View) => void; sidebarOpen: boolean; setSidebarOpen: (open: boolean) => void }) {
  return <div className="app-shell"><button className="mobile-menu" onClick={() => setSidebarOpen(!sidebarOpen)} aria-label="開啟選單">{sidebarOpen ? <X /> : <Menu />}</button><aside className={sidebarOpen ? 'sidebar open' : 'sidebar'}><div className="brand"><div className="brand-mark"><Headphones size={20} /></div><div><strong>企業客服 AI 工單 Copilot</strong><span>
<span>AI Customer Support Ticket Copilot</span></span></div></div><nav aria-label="主要導覽">{navItems.map((item) => <button key={item.id} className={view === item.id ? 'active' : ''} onClick={() => navigate(item.id)}><item.icon size={19} /><span>{item.label}</span></button>)}</nav><div className="sidebar-bottom"><div className="sidebar-support"><button><CircleHelp size={18} />說明中心</button><button><Settings size={18} />系統設定</button></div><button className="agent" aria-label="目前客服人員"><span>林</span><div><strong>林佳蓉</strong><small>客服專員</small></div><ChevronDown size={15} /></button></div></aside><div className="content-shell">{children}</div></div>
}

function MetricCard({ label, value, note, icon, tone }: { label: string; value: string | number; note: string; icon: React.ReactNode; tone: string }) { return <article className="metric-card"><div className={`metric-icon ${tone}`}>{icon}</div><div><span>{label}</span><strong>{value}</strong><small>{note}</small></div></article> }

function Placeholder({ view }: { view: View }) { const labels = { customers: '客戶', knowledge: '知識庫', analytics: '分析', dashboard: '', tickets: '' }; return <main className="placeholder"><div className="placeholder-icon"><Inbox size={28} /></div><p className="eyebrow">FOUNDATION READY</p><h1>{labels[view]}功能將於下一階段推出</h1><p>目前版本專注於完整、可展示的工單處理流程。</p><button className="button secondary" onClick={() => window.location.reload()}>返回儀表板</button></main> }

export default App
