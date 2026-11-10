import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { AlertTriangle, Inbox } from 'lucide-react'
import { AppShell, type ProductView } from './components/AppShell'
import { DashboardPage } from './components/DashboardPage'
import { AnalyticsPage } from './components/AnalyticsPage'
import { KnowledgePage } from './components/KnowledgePage'
import { CreateTicketModal } from './components/CreateTicketModal'
import { TicketWorkspace } from './components/TicketWorkspace'
import { normalizeChannelInput } from './services/channelAdapterService'
import {
  createTicketApi,
  AiWorkflowRequestError,
  getTicketApi,
  loadTickets,
  runTicketAiWorkflowApi,
  resolveTicketApi,
  sendEmailReplyAndResolveApi,
  simulateSendApi,
} from './services/ticketService'
import type { Ticket, TicketInput } from './types/ticket'
import type { AiPipelineState } from './types/ui'
import { editReply, hasUnsavedReply, replyOrigin, type SessionReplies } from './utils/sessionReply'
import { useGuardedNavigation } from './hooks/useGuardedNavigation'

type AppRoute =
  | { page: 'dashboard' }
  | { page: 'knowledge' }
  | { page: 'analytics' }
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

  if (normalizedPath === '/knowledge' || normalizedPath === '/analytics') {
    return { page: normalizedPath === '/knowledge' ? 'knowledge' : 'analytics' }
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

function App() {
  const [tickets, setTickets] = useState<Ticket[]>([])
  const [route, setRoute] = useState<AppRoute>(() => readRoute())
  const [queueTicketId, setQueueTicketId] = useState<number | null>(null)
  const [showCreate, setShowCreate] = useState(false)
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState<'All' | Ticket['status']>('All')
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [isLoadingTickets, setIsLoadingTickets] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [reloadCount, setReloadCount] = useState(0)
  // Memory-only drafts survive module navigation, but are never claimed as saved.
  const [sessionReplies, setSessionReplies] = useState<SessionReplies>({})
  const [aiPipelineStates, setAiPipelineStates] = useState<Record<string, AiPipelineState>>({})
  const generationRequests = useRef(new Set<number>())
  const persistedRevision = useRef(0)
  const refreshPending = useRef(false)
  const refreshTickets = () => {
    if (refreshPending.current) return
    refreshPending.current = true
    setReloadCount(count => count + 1)
  }

  useEffect(() => {
    let cancelled = false

    const fetchTickets = async () => {
      const revision = persistedRevision.current
      setIsLoadingTickets(true)
      try {
        const loadedTickets = await loadTickets()

        if (!cancelled) {
          // A list GET begun before a completed create/generation/send must not
          // replace its newer persisted response. Human edits live separately.
          if (revision === persistedRevision.current) setTickets(loadedTickets)
          setQueueTicketId(current => current ?? newestFirst(loadedTickets)[0]?.backendId ?? null)
          setLoadError('')
        }
      } catch (error) {
        console.error('Failed to load tickets:', error)

        if (!cancelled) {
          setLoadError('目前無法載入工單資料，請確認後端服務後再重新整理。')
        }
      } finally {
        refreshPending.current = false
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
  const view: ProductView = route.page === 'ticket' ? 'tickets' : route.page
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

  const navigateToPath = (path: string) => {
    const accepted = guardedNavigate(path)
    if (accepted) setSidebarOpen(false)
    return accepted
  }

  const navigate = (nextView: ProductView) => {
    navigateToPath(nextView === 'dashboard' ? '/' : `/${nextView}`)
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

  // The 201 response confirms persistence. AI is a separate, non-awaited
  // request: its failure belongs to the workspace, not the creation form.
  persistedRevision.current += 1
  setTickets((current) => [savedTicket, ...current.filter((ticket) => ticket.id !== savedTicket.id)])
  openTicket(savedTicket)
  if (!savedTicket.aiDraftStatus) void generateDraft(savedTicket)

}
const resolveTicket = async (
  ticketId: string,
  finalResponse: string
) => {
  const ticket = tickets.find(
    (ticket) => ticket.id === ticketId
  )

  if (!ticket) return

  const resolvedTicket = import.meta.env.VITE_EMAIL_MODE === 'demo'
    ? await simulateSendApi(ticket.backendId, finalResponse, replyOrigin(ticket, sessionReplies))
    : ticket.channel === 'Email'
    ? await sendEmailReplyAndResolveApi(ticket.backendId, finalResponse, replyOrigin(ticket, sessionReplies))
    : await resolveTicketApi(ticket.backendId, finalResponse, replyOrigin(ticket, sessionReplies))

  persistedRevision.current += 1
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

  const generateDraft = async (ticket: Ticket) => {
    if (ticket.status === 'Resolved' || ticket.aiSuggestedReply.trim() || generationRequests.current.has(ticket.backendId)) return
    if (ticket.aiDraftStatus && ticket.aiDraftStatus !== 'failed') return
    const previousReply = sessionReplies[ticket.id]
    if (previousReply?.text.trim() && !window.confirm('產生 AI 建議會取代目前人工文字；是否繼續？')) return
    generationRequests.current.add(ticket.backendId)
    setAiPipelineStates(current => ({ ...current, [ticket.id]: {
      stage: 'reply', status: 'processing', message: '正在檢索相關企業知識並產生建議草稿…',
    } }))
    let retryAllowed = true
    try {
      await runTicketAiWorkflowApi(ticket.backendId)
    } catch (error) {
      // Keep provider payloads out of the UI. No automatic workflow retry.
      retryAllowed = error instanceof AiWorkflowRequestError && error.retryAllowed
    }
    try {
      // Refresh persisted partial progress too; this GET never generates anything.
      const refreshed = await getTicketApi(ticket.backendId)
      if (refreshed.aiDraftStatus) retryAllowed = refreshed.aiDraftStatus === 'failed'
      persistedRevision.current += 1
      setTickets(current => current.map(item => item.backendId === ticket.backendId ? refreshed : item))
      if (refreshed.aiSuggestedReply.trim()) {
        setSessionReplies(current => {
          if (current[ticket.id] !== previousReply) return current
          const next = { ...current }
          delete next[ticket.id]
          return next
        })
        setAiPipelineStates(current => {
          const next = { ...current }
          delete next[ticket.id]
          return next
        })
        return
      }
    } catch {
      // An unavailable refresh is not evidence that generation succeeded.
      retryAllowed = false
    } finally {
      generationRequests.current.delete(ticket.backendId)
    }
    setAiPipelineStates(current => ({ ...current, [ticket.id]: {
      stage: 'reply', status: 'error', retryAllowed,
      message: retryAllowed ? '外部 AI 或知識服務目前無法完成請求。案件已保存，可以稍後再試。' : '連線中斷或等待逾時，無法確認生成是否已完成。案件已保存；請重新載入確認結果，勿立即再次產生。也可切換到已保存的案例繼續展示。',
    } }))
  }

  // Only observe backend-owned work. Refresh/StrictMode never starts paid work.
  const pendingTicketId = selectedTicket && ['pending', 'running'].includes(selectedTicket.aiDraftStatus ?? '')
    ? selectedTicket.backendId : null
  useEffect(() => {
    if (pendingTicketId === null) return
    let cancelled = false
    let timer: ReturnType<typeof setTimeout>
    const deadline = Date.now() + 180000
    const poll = async () => {
      try {
        const refreshed = await getTicketApi(pendingTicketId)
        if (cancelled) return
        persistedRevision.current += 1
        setTickets(current => current.map(ticket => ticket.backendId === pendingTicketId ? refreshed : ticket))
        if (!['pending', 'running'].includes(refreshed.aiDraftStatus ?? '')) return
      } catch {
        // A failed GET is not a failed model call and must not enable retry.
      }
      if (cancelled) return
      if (Date.now() >= deadline) {
        setTickets(current => current.map(ticket => ticket.backendId === pendingTicketId
          ? { ...ticket, aiDraftStatus: 'unknown' } : ticket))
        return
      }
      timer = setTimeout(() => void poll(), 1500)
    }
    timer = setTimeout(() => void poll(), 1000)
    return () => { cancelled = true; clearTimeout(timer) }
  }, [pendingTicketId])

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
          onRetry={refreshTickets}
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
          onRetry={refreshTickets}
          isLoading={isLoadingTickets}
          loadError={loadError}
          aiPipelineStates={aiPipelineStates}
          onGenerate={ticket => void generateDraft(ticket)}
          sessionReplies={sessionReplies}
          onEditReply={(ticket, text) => setSessionReplies((current) => editReply(ticket, current, text))}
          onMarkManualReply={(ticket) => setSessionReplies(current => ({ ...current, [ticket.id]: {
            text: current[ticket.id]?.text ?? (ticket.finalResponse || ticket.aiSuggestedReply),
            baseline: current[ticket.id]?.baseline ?? (ticket.finalResponse || ticket.aiSuggestedReply),
            aiSource: '',
          } }))}
        />
      ) : view === 'dashboard' ? <DashboardPage tickets={tickets} isLoading={isLoadingTickets} loadError={loadError} onRetry={refreshTickets} onOpen={openTicket} onTickets={() => navigate('tickets')} onCreate={() => setShowCreate(true)} />
        : view === 'knowledge' ? <KnowledgePage />
        : view === 'analytics' ? <AnalyticsPage tickets={tickets} isLoading={isLoadingTickets} loadError={loadError} onRetry={refreshTickets} /> : null}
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

export default App
