import { lazy, Suspense, useRef, useState } from 'react'
import { AlertTriangle, Inbox, LoaderCircle } from 'lucide-react'
import type { Ticket } from '../types/ticket'
import type { AiPipelineState } from '../types/ui'
import { EmailSendError } from '../services/ticketService'
import { TicketListPanel, type TicketFilter } from './TicketListPanel'
import { TicketHeader } from './TicketHeader'
import { hasAnalysis } from '../utils/ticketPresentation'
import { AIAnalysisPanel, CustomerMessage, KnowledgeMatches } from './TicketContext'
import { DraftEditor, HumanReviewAction } from './DraftEditor'
import { DraftQualityPanel } from './QualityPanel'
import { hasUnsavedReply, replyText, replyOrigin, type SessionReplies } from '../utils/sessionReply'

const QualityEvalDemoPanel = lazy(() => import('./QualityEvalDemoPanel'))

interface Props {
  tickets: Ticket[]
  selectedTicket?: Ticket
  search: string
  statusFilter: TicketFilter
  onSearchChange: (value: string) => void
  onFilterChange: (value: TicketFilter) => void
  onSelectTicket: (ticket: Ticket) => boolean | void
  onCreate: () => void
  onResolve: (ticketId: string, finalResponse: string) => Promise<void>
  onRetry: () => void
  isLoading: boolean
  loadError: string
  aiPipelineStates: Record<string, AiPipelineState>
  sessionReplies: SessionReplies
  onEditReply: (ticket: Ticket, text: string) => void
  onMarkManualReply?: (ticket: Ticket) => void
  onGenerate?: (ticket: Ticket) => void
}

export function TicketWorkspace({ tickets, selectedTicket: ticket, search, statusFilter, onSearchChange, onFilterChange, onSelectTicket, onCreate, onResolve, onRetry, isLoading, loadError, aiPipelineStates, sessionReplies, onEditReply, onMarkManualReply, onGenerate }: Props) {
  const [busy, setBusy] = useState<Record<string, boolean>>({})
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [uncertain, setUncertain] = useState<Record<string, boolean>>({})
  const [queueOpen, setQueueOpen] = useState(false)
  const inFlight = useRef(new Set<string>())
  const scrollArea = useRef<HTMLDivElement>(null)
  const editorArea = useRef<HTMLDivElement>(null)
  const knowledgeArea = useRef<HTMLElement>(null)
  const draft = ticket ? replyText(ticket, sessionReplies) : ''
  const serverPipeline: AiPipelineState | undefined = !ticket || ticket.aiSuggestedReply.trim() ? undefined
    : ticket.aiDraftStatus === 'pending' || ticket.aiDraftStatus === 'running'
      ? { stage: 'reply', status: 'processing', message: '工單已保存，AI 正在自動檢索企業知識並產生建議草稿…' }
      : ticket.aiDraftStatus === 'failed'
        ? { stage: 'reply', status: 'error', retryAllowed: true, message: 'AI 草稿產生失敗，案件已保存，可人工處理或按一次重新嘗試。' }
        : ticket.aiDraftStatus === 'unknown'
          ? { stage: 'reply', status: 'error', retryAllowed: false, message: '無法確認先前生成狀態；請重新載入確認，勿重複產生。案件仍可人工處理。' }
          : undefined
  const localPipeline = ticket ? aiPipelineStates[ticket.id] : undefined
  const pipeline = serverPipeline?.status === 'processing' && localPipeline?.status !== 'processing'
    ? serverPipeline : localPipeline ?? serverPipeline
  const generatingDraft = pipeline?.status === 'processing' && pipeline.stage === 'reply'
  const setDraft = (value: string) => {
    if (!ticket) return
    onEditReply(ticket, value)
    if (!uncertain[ticket.id]) setErrors((current) => ({ ...current, [ticket.id]: '' }))
  }
  const submit = async () => {
    if (!ticket || ticket.status === 'Resolved' || !draft.trim() || uncertain[ticket.id] || inFlight.current.has(ticket.id)) return
    const id = ticket.id
    inFlight.current.add(id)
    setBusy((current) => ({ ...current, [id]: true }))
    setErrors((current) => ({ ...current, [id]: '' }))
    try { await onResolve(id, draft.trim()) }
    catch (error) {
      if (import.meta.env.VITE_EMAIL_MODE === 'demo') {
        setErrors((current) => ({ ...current, [id]: '無法確認模擬發送是否已保存。請先重新載入工單核對狀態，勿立即重送；人工編輯內容仍保留。未寄送真實 Email。' }))
        return
      }
      const needsVerification = import.meta.env.VITE_EMAIL_MODE !== 'demo' && ticket.channel === 'Email' && (!(error instanceof EmailSendError) || error.outcome === 'uncertain')
      if (needsVerification) setUncertain((current) => ({ ...current, [id]: true }))
      setErrors((current) => ({ ...current, [id]: needsVerification ? '無法確認傳送或儲存是否完成。請先核對寄件匣或請管理員確認寄送紀錄，勿直接重寄。人工內容仍保留；此重寄保護只保留於本次工作階段，重新整理不代表可以安全重寄。' : ticket.channel === 'Email' ? '本次操作未提交郵件或被明確拒絕。請確認後端工單／寄件狀態、設定及輸入後再操作；內容仍保留。' : '最終回覆未能儲存，請稍後再試；編輯內容仍保留。' }))
    } finally {
      inFlight.current.delete(id)
      setBusy((current) => ({ ...current, [id]: false }))
    }
  }
  const review = () => {
    if (!ticket) return
    const container = scrollArea.current
    const target = editorArea.current
    if (container && target) {
      container.scrollTo({ top: container.scrollTop + target.getBoundingClientRect().top - container.getBoundingClientRect().top - 16, behavior: 'auto' })
    }
    requestAnimationFrame(() => editorArea.current?.querySelector('textarea')?.focus({ preventScroll: true }))
  }
  const viewKnowledge = () => {
    const container = scrollArea.current
    const target = knowledgeArea.current
    if (!container || !target) return
    const disclosure = target.querySelector('details')
    if (disclosure) disclosure.open = true
    container.scrollTo({ top: container.scrollTop + target.getBoundingClientRect().top - container.getBoundingClientRect().top - 16, behavior: 'auto' })
    target.focus({ preventScroll: true })
  }
  return <main className={`agent-workspace ${queueOpen ? 'queue-open' : ''}`}>
    <button className="mobile-queue-toggle" aria-expanded={queueOpen} aria-controls="ticket-queue" onClick={() => setQueueOpen(!queueOpen)}>{queueOpen ? '收合工單列表' : '選擇工單'} · {tickets.length} 筆</button>
    <TicketListPanel tickets={tickets} selectedId={ticket?.id} search={search} filter={statusFilter} onSearch={onSearchChange} onFilter={onFilterChange} onSelect={(next) => { if (onSelectTicket(next) !== false) { scrollArea.current?.scrollTo({ top: 0 }); setQueueOpen(false); requestAnimationFrame(() => scrollArea.current?.focus({ preventScroll: true })) } }} onCreate={onCreate} isLoading={isLoading} loadError={loadError} onRetry={onRetry} />
    {ticket ? <section className="human-work-area" aria-label="工單工作區">
      <TicketHeader ticket={ticket} pipeline={pipeline} />
      <div className="work-scroll" ref={scrollArea} key={ticket.backendId} tabIndex={0} role="region" aria-label="原文、知識與回覆查證區">
        <div className="workspace-content">
          <div className="verification-grid">
              <CustomerMessage ticket={ticket} />
            <div ref={editorArea} className="draft-anchor">
              {pipeline && <div className={`pipeline-notice ${pipeline.status}`} role={pipeline.status === 'error' ? 'alert' : 'status'} aria-live="polite"><span>{pipeline.status === 'processing' ? <LoaderCircle size={17} className="spin" /> : <AlertTriangle size={17} />}</span><div><strong>{pipeline.status === 'processing' ? 'AI 正在準備回覆' : '暫時無法產生 AI 建議'}</strong><span>{pipeline.message}</span>{pipeline.status === 'processing' && <small>可能需要一些時間，請勿重複提交。</small>}</div></div>}
              {onGenerate && ticket.status === 'Open' && !ticket.aiSuggestedReply.trim() && <div className="generation-action"><p>可根據此案件與企業知識庫產生建議回覆，寄送前仍需人工確認。</p>{pipeline?.status === 'error' && pipeline.retryAllowed === false ? <button className="button secondary" onClick={onRetry}>重新載入工單</button> : <button className="button primary" disabled={pipeline?.status === 'processing' || Boolean(busy[ticket.id])} onClick={() => onGenerate(ticket)}>{pipeline?.status === 'processing' ? '正在產生 AI 建議…' : pipeline?.status === 'error' ? '重新嘗試' : '產生 AI 建議'}</button>}</div>}
              <DraftEditor ticket={ticket} draft={draft} responseOrigin={replyOrigin(ticket, sessionReplies)} onChange={setDraft} isBusy={Boolean(busy[ticket.id]) || generatingDraft} unsaved={hasUnsavedReply(ticket, sessionReplies)} knowledgeLoading={isLoading} onViewKnowledge={ticket.relevantKnowledge.length || !onGenerate ? viewKnowledge : undefined} />
            </div>
            {ticket.documentRagMode && ticket.documentGenerationId && <DraftQualityPanel key={`check:${ticket.backendId}:${ticket.documentGenerationId}`} ticketId={ticket.backendId} draftId={ticket.documentGenerationId} edited={draft.trim() !== ticket.aiSuggestedReply.trim()} />}
            {import.meta.env.VITE_ENABLE_QUALITY_EVAL_DEMO === 'true' && <Suspense fallback={<p>正在載入品質實驗面板…</p>}><QualityEvalDemoPanel key={`eval:${ticket.backendId}:${ticket.documentGenerationId ?? 'none'}`} ticket={ticket} draft={draft} onAdopt={setDraft} /></Suspense>}
            {ticket.status === 'Open' && onMarkManualReply && replyOrigin(ticket, sessionReplies) !== 'manual' && <button className="text-button" disabled={Boolean(busy[ticket.id])} onClick={() => onMarkManualReply(ticket)}>此回覆為純人工撰寫（保留文字）</button>}
            {(ticket.relevantKnowledge.length > 0 || (ticket.documentRagMode && ticket.aiSuggestedReply.trim()) || !onGenerate) && <KnowledgeMatches ticket={ticket} pipeline={pipeline} onRetry={onRetry} isReloading={isLoading} sectionRef={knowledgeArea} />}
            {hasAnalysis(ticket) && <details className="analysis-disclosure"><summary>案件輔助資訊（選用）</summary><AIAnalysisPanel ticket={ticket} /></details>}
          </div>
        </div>
      </div>
      <HumanReviewAction ticket={ticket} draft={draft} isBusy={Boolean(busy[ticket.id])} generationPending={generatingDraft} sendUncertain={Boolean(uncertain[ticket.id])} onConfirmUnsent={() => {
        if (window.confirm('只有人工確認郵件未寄出，且後端沒有提交紀錄，才可解除本次工作階段的重寄暫停。若仍不確定請取消；系統並未自動驗證寄件匣。')) {
          setUncertain((current) => ({ ...current, [ticket.id]: false }))
          setErrors((current) => ({ ...current, [ticket.id]: '' }))
        }
      }} error={errors[ticket.id] || ''} onSubmit={() => void submit()} onReview={review} />
    </section> : <section className="agent-workspace-empty" role={loadError ? 'alert' : 'status'}><Inbox size={30} /><h1>{isLoading ? '正在載入工單' : loadError ? '無法載入工單' : '目前沒有工單'}</h1><p>{isLoading ? '正在取得工單與已連結知識。' : loadError || '建立第一張工單，開始客服處理流程。'}</p>{loadError && <button className="button secondary" onClick={onRetry}>重新載入</button>}</section>}
  </main>
}
