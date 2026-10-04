import { useCallback, useEffect, useMemo, useState } from 'react'
import { AlertTriangle, CheckCircle2, ChevronRight, Clock3, Inbox, Plus } from 'lucide-react'
import { AppShell } from './components/AppShell'
import { CreateTicketModal } from './components/CreateTicketModal'
import { TicketWorkspace } from './components/TicketWorkspace'
import { normalizeChannelInput } from './services/channelAdapterService'
import {
  createTicketApi,
  getTicketApi,
  getTicketKnowledgeApi,
  loadTickets,
  resolveTicketApi,
  runTicketAiWorkflowApi,
  sendEmailReplyAndResolveApi,
} from './services/ticketService'
import type { Ticket, TicketInput } from './types/ticket'
import type { AiPipelineState } from './types/ui'
import { editReply, hasUnsavedReply, replyOrigin, type SessionReplies } from './utils/sessionReply'
import { useGuardedNavigation } from './hooks/useGuardedNavigation'

type View = 'dashboard' | 'tickets'

type AppRoute =
  | { page: 'dashboard' }
  | { page: 'tickets' }
  | { page: 'ticket'; ticketId: number | null }

function readRoute(pathname = window.location.pathname): AppRoute {
  const normalizedPath = pathname !== '/' ? pathname.replace(/\/+$/, '') : pathname

  if (normalizedPath === '/' || normalizedPath === '/dashboard') {
    return { page: 'dashboard' }
  }

  if (normalizedPath === '/tickets') {
    return { page: 'tickets' }
  }

  const ticketRouteMatch = normalizedPath.match(/^\/tickets\/([^/]+)$/)
  if (ticketRouteMatch) {
    const ticketId = Number(ticketRouteMatch[1])
    return {
      page: 'ticket',
      ticketId: Number.isSafeInteger(ticketId) && ticketId > 0 ? ticketId : null,
    }
  }

  return { page: 'dashboard' }
}

function ticketPath(ticket: Ticket): string {
  return `/tickets/${ticket.backendId}`
}

function newestFirst(items: Ticket[]): Ticket[] {
  return [...items].sort((first, second) =>
    new Date(second.createdAt).getTime() - new Date(first.createdAt).getTime())
}

function formatRelativeTime(value: string): string {
  const elapsedMinutes = Math.max(0, Math.floor((Date.now() - new Date(value).getTime()) / 60000))
  if (elapsedMinutes < 1) return '剛剛'
  if (elapsedMinutes < 60) return `${elapsedMinutes} 分鐘前`
  if (elapsedMinutes < 1440) return `${Math.floor(elapsedMinutes / 60)} 小時前`
  return `${Math.floor(elapsedMinutes / 1440)} 天前`
}

function App() {
  const [tickets, setTickets] = useState<Ticket[]>([])
  const [route, setRoute] = useState<AppRoute>(() => readRoute())
  const [queueTicketId, setQueueTicketId] = useState<number | null>(null)
  const [showCreate, setShowCreate] = useState(false)
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState<'All' | Ticket['status'] | 'High'>('All')
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [isLoadingTickets, setIsLoadingTickets] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [reloadCount, setReloadCount] = useState(0)
  const [aiPipelineStates, setAiPipelineStates] = useState<Record<string, AiPipelineState>>({})
  // Memory-only drafts survive module navigation, but are never claimed as saved.
  const [sessionReplies, setSessionReplies] = useState<SessionReplies>({})

  useEffect(() => {
    let cancelled = false

    const fetchTickets = async () => {
      setIsLoadingTickets(true)
      try {
        const loadedTickets = await loadTickets()

        if (!cancelled) {
          setTickets(loadedTickets)
          setQueueTicketId(current => current ?? newestFirst(loadedTickets)[0]?.backendId ?? null)
          setLoadError('')
        }
      } catch (error) {
        console.error('Failed to load tickets:', error)

        if (!cancelled) {
          setLoadError('目前無法載入工單資料，請確認後端服務後再重新整理。')
        }
      } finally {
        if (!cancelled) {
          setIsLoadingTickets(false)
        }
      }
    }

    void fetchTickets()

    return () => {
      cancelled = true
    }
  }, [reloadCount])

  const sortedTickets = useMemo(() => newestFirst(tickets), [tickets])
  const selectedTicket = route.page === 'ticket' && route.ticketId !== null
    ? sortedTickets.find((ticket) => ticket.backendId === route.ticketId)
    : route.page === 'tickets'
      ? sortedTickets.find((ticket) => ticket.backendId === queueTicketId)
      : undefined
  const view: View = route.page === 'dashboard' ? 'dashboard' : 'tickets'
  const changeRoute = useCallback((path: string) => {
    const next = readRoute(path)
    if (next.page === 'ticket' && next.ticketId !== null) setQueueTicketId(next.ticketId)
    setRoute(next)
  }, [])
  const guardedNavigate = useGuardedNavigation(
    Boolean(selectedTicket && hasUnsavedReply(selectedTicket, sessionReplies)),
    tickets.some((ticket) => hasUnsavedReply(ticket, sessionReplies)),
    changeRoute,
  )

  const metrics = useMemo(() => {
    const open = tickets.filter((ticket) => ticket.status === 'Open').length
    const high = tickets.filter((ticket) => ticket.status === 'Open' && ticket.priority === 'High').length
    const resolvedTickets = tickets.filter((ticket) => ticket.status === 'Resolved')
    return { open, high, resolved: resolvedTickets.length }
  }, [tickets])

  const priorityTickets = useMemo(() => sortedTickets
    .filter((ticket) => ticket.status === 'Open')
    .sort((first, second) => {
      const priorityDifference = Number(second.priority === 'High') - Number(first.priority === 'High')
      return priorityDifference || new Date(second.createdAt).getTime() - new Date(first.createdAt).getTime()
    })
    .slice(0, 6), [sortedTickets])

  const navigateToPath = (path: string) => {
    const accepted = guardedNavigate(path)
    if (accepted) setSidebarOpen(false)
    return accepted
  }

  const navigate = (nextView: View) => {
    navigateToPath(nextView === 'dashboard' ? '/' : '/tickets')
  }

  const openTicket = (ticket: Ticket) => {
    return navigateToPath(ticketPath(ticket))
  }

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
  })

  // Ticket persistence is independent from AI availability. Show the saved
  // ticket immediately, then progressively merge only real AI results.
  setTickets((current) => [savedTicket, ...current.filter((ticket) => ticket.id !== savedTicket.id)])
  openTicket(savedTicket)

  setAiPipelineStates((current) => ({
    ...current,
    [savedTicket.id]: { stage: 'analysis', status: 'processing', message: '正在分析工單並準備相關知識與建議回覆…' },
  }))

  void continueAiPipeline(savedTicket)
}

const mergeTicket = (ticketId: string, changes: Partial<Ticket>) => {
  setTickets((current) => current.map((ticket) =>
    ticket.id === ticketId ? { ...ticket, ...changes } : ticket))
}

const setPipelineError = (ticketId: string, stage: AiPipelineState['stage'], message: string) => {
  setAiPipelineStates((current) => ({
    ...current,
    [ticketId]: { stage, status: 'error', message },
  }))
}

const continueAiPipeline = async (savedTicket: Ticket) => {
  let workflow
  try {
    workflow = await runTicketAiWorkflowApi(savedTicket.backendId)
  } catch (error) {
    console.error('Failed to run Ticket AI workflow:', error)
    setPipelineError(savedTicket.id, 'analysis', 'AI 輔助流程目前無法完成。工單已保存，你仍可人工處理。')
    return
  }

  let persistedResult: [Ticket, Ticket['relevantKnowledge']]
  try {
    persistedResult = await Promise.all([
      getTicketApi(savedTicket.backendId),
      getTicketKnowledgeApi(savedTicket.backendId),
    ])
  } catch (error) {
    console.error('Failed to refresh persisted AI workflow result:', error)
    setPipelineError(savedTicket.id, 'knowledge', 'AI 輔助內容已處理，但目前無法重新載入完整結果。請重新整理後確認。')
    return
  }

  const [persistedTicket, persistedKnowledge] = persistedResult

  mergeTicket(savedTicket.id, {
    aiSummary: persistedTicket.aiSummary,
    category: persistedTicket.category,
    priority: persistedTicket.priority,
    aiSuggestedReply: persistedTicket.aiSuggestedReply,
    relevantKnowledge: persistedKnowledge,
    knowledgeLoadError: false,
  })

  if (workflow.retrieval.status === 'failed') {
    setPipelineError(savedTicket.id, 'knowledge', '知識檢索或保存目前無法完成。工單已保存，你仍可人工處理。')
  } else if (!workflow.retrieval.knowledge_ids.length) {
    setPipelineError(savedTicket.id, 'knowledge', '未找到可用的相關知識，請人工確認。')
  } else if (workflow.reply.status !== 'succeeded') {
    setPipelineError(savedTicket.id, 'reply', 'AI 建議回覆目前無法產生。你仍可人工撰寫最終回覆。')
  } else if (workflow.analysis.status === 'failed') {
    setPipelineError(savedTicket.id, 'analysis', 'AI 分析目前無法取得。工單已保存，你仍可依客戶原始訊息人工處理。')
  } else {
    setAiPipelineStates((current) => {
      const next = { ...current }
      delete next[savedTicket.id]
      return next
    })
  }
}
const resolveTicket = async (
  ticketId: string,
  finalResponse: string
) => {
  const ticket = tickets.find(
    (ticket) => ticket.id === ticketId
  )

  if (!ticket) return

  const resolvedTicket = ticket.channel === 'Email'
    ? await sendEmailReplyAndResolveApi(ticket.backendId, finalResponse, replyOrigin(ticket, sessionReplies))
    : await resolveTicketApi(ticket.backendId, finalResponse, replyOrigin(ticket, sessionReplies))

  setTickets((current) =>
    current.map((currentTicket) =>
      currentTicket.backendId === resolvedTicket.backendId
        ? {
            ...resolvedTicket,
            relevantKnowledge: currentTicket.relevantKnowledge,
            knowledgeLoadError: currentTicket.knowledgeLoadError,
          }
        : currentTicket
    )
  )
}

  return (
    <AppShell view={view} navigate={navigate} sidebarOpen={sidebarOpen} setSidebarOpen={setSidebarOpen}>
      {view === 'tickets' && route.page === 'ticket' && (
        route.ticketId === null
        || !selectedTicket
      ) ? (
        <TicketRouteState
          isLoading={route.ticketId !== null && isLoadingTickets}
          loadError={route.ticketId !== null ? loadError : ''}
          onBack={() => navigate('tickets')}
          onRetry={() => setReloadCount((count) => count + 1)}
        />
      ) : view === 'tickets' ? (
        <TicketWorkspace
          tickets={sortedTickets}
          selectedTicket={selectedTicket}
          search={search}
          statusFilter={statusFilter}
          onSearchChange={setSearch}
          onFilterChange={setStatusFilter}
          onSelectTicket={openTicket}
          onCreate={() => setShowCreate(true)}
          onResolve={resolveTicket}
          onRetry={() => setReloadCount((count) => count + 1)}
          isLoading={isLoadingTickets}
          loadError={loadError}
          aiPipelineStates={aiPipelineStates}
          sessionReplies={sessionReplies}
          onEditReply={(ticket, text) => setSessionReplies((current) => editReply(ticket, current, text))}
          onMarkManualReply={(ticket) => setSessionReplies(current => ({ ...current, [ticket.id]: {
            text: current[ticket.id]?.text ?? (ticket.finalResponse || ticket.aiSuggestedReply),
            baseline: current[ticket.id]?.baseline ?? (ticket.finalResponse || ticket.aiSuggestedReply),
            aiSource: '',
          } }))}
        />
      ) : view === 'dashboard' ? (
        <main className="main-page">
          <header className="page-header">
            <div><p className="eyebrow">客服營運</p><h1>客服營運總覽</h1><p>掌握待處理案件，讓 AI 輔助每一次客服決策。</p></div>
            <button className="button primary create-button" onClick={() => setShowCreate(true)}><Plus size={18} />建立工單</button>
          </header>

          {loadError && <div className="system-notice error" role="alert"><AlertTriangle size={18} /><div><strong>工單資料載入失敗</strong><span>{loadError}</span></div><button className="button secondary" onClick={() => setReloadCount((count) => count + 1)} disabled={isLoadingTickets}>重新載入</button></div>}
          {isLoadingTickets && <div className="system-notice" role="status"><span className="loading-dot" /><div><strong>正在載入工單資料</strong><span>正在連線至客服工單服務。</span></div></div>}

          <>
            <section className="metrics-grid">
              <MetricCard label="待處理工單" value={isLoadingTickets || loadError ? '—' : metrics.open} note="需要客服決策" icon={<Inbox size={20} />} tone="blue" />
              <MetricCard label="高優先待處理" value={isLoadingTickets || loadError ? '—' : metrics.high} note="優先檢視 High 工單" icon={<Clock3 size={20} />} tone="red" />
              <MetricCard label="已結案" value={isLoadingTickets || loadError ? '—' : metrics.resolved} note="已儲存最終回覆" icon={<CheckCircle2 size={20} />} tone="green" />
            </section>
          </>

          <section className="attention-panel">
            <div className="tickets-header"><div><h2>需要優先處理</h2><p>高優先工單優先，其次依建立時間由新到舊。</p></div><button className="text-button" onClick={() => navigate('tickets')}>查看全部工單 <ChevronRight size={16} /></button></div>
            <div className="attention-list">
              {priorityTickets.map((ticket) => <button className="attention-row" key={ticket.id} onClick={() => openTicket(ticket)}>
                <div className="attention-subject"><strong>{ticket.subject}</strong><span>{ticket.id} · {ticket.customerName}</span></div>
                <span className="attention-category">{ticket.category}</span>
                <span className={`queue-priority ${ticket.priority.toLowerCase()}`}><i />{ticket.priority}</span>
                <time>{formatRelativeTime(ticket.createdAt)}</time>
                <ChevronRight size={17} />
              </button>)}
              {!priorityTickets.length && <div className="empty-list"><Inbox size={26} /><strong>{isLoadingTickets ? '正在載入待處理工單' : loadError ? '工單資料暫時無法取得' : '目前沒有待處理工單'}</strong><span>{isLoadingTickets || loadError ? '尚未顯示完整工單資料。' : '新的待處理工單會顯示在這裡。'}</span></div>}
            </div>
          </section>
        </main>
      ) : null}
      {showCreate && <CreateTicketModal onClose={() => setShowCreate(false)} onCreate={createTicket} />}
    </AppShell>
  )
}

function TicketRouteState({
  isLoading,
  loadError,
  onBack,
  onRetry,
}: {
  isLoading: boolean
  loadError: string
  onBack: () => void
  onRetry: () => void
}) {
  if (isLoading) {
    return (
      <main className="agent-workspace-empty" role="status" aria-live="polite">
        <span className="loading-dot" />
        <h1>正在載入工單</h1>
        <p>正在從客服工單服務取得資料。</p>
      </main>
    )
  }

  return (
    <main className="agent-workspace-empty">
      {loadError ? <AlertTriangle size={30} /> : <Inbox size={30} />}
      <h1>{loadError ? '無法載入工單' : '找不到此工單'}</h1>
      <p>{loadError || '此工單不存在，或已無法存取。'}</p>
      <button className="button secondary" onClick={onBack}>返回工單列表</button>
      {loadError && <button className="button secondary" onClick={onRetry}>重新載入</button>}
    </main>
  )
}

function MetricCard({ label, value, note, icon, tone }: { label: string; value: string | number; note: string; icon: React.ReactNode; tone: string }) { return <article className="metric-card"><div className={`metric-icon ${tone}`}>{icon}</div><div><span>{label}</span><strong>{value}</strong><small>{note}</small></div></article> }

export default App
