import { Check, Circle, Clock3, Mail, ShieldCheck, X } from 'lucide-react'
import type { Ticket } from '../types/ticket'
import type { AiPipelineState } from '../types/ui'
import { PriorityBadge, StatusBadge } from './TicketBadges'
import { hasAnalysis, formatDate } from '../utils/ticketPresentation'

function WorkflowStepper({ ticket, pipeline }: { ticket: Ticket; pipeline?: AiPipelineState }) {
  const steps = [
    { label: 'AI 分析', stage: 'analysis', complete: hasAnalysis(ticket) },
    { label: '知識來源', stage: 'knowledge', complete: ticket.relevantKnowledge.length > 0 && !ticket.knowledgeLoadError },
    { label: 'AI 草稿', stage: 'reply', complete: Boolean(ticket.aiSuggestedReply.trim()) },
    { label: '人工審核', stage: 'review', complete: ticket.status === 'Resolved' },
  ]
  return <ol className="ticket-workflow" aria-label="工單處理流程">{steps.map((step, index) => {
    // The single workflow request doesn't stream stage events. Never invent progress.
    const failed = pipeline?.status === 'error' && pipeline.stage === step.stage
    const current = step.stage === 'review' && !step.complete && pipeline?.status !== 'processing'
    const state = failed ? 'failed' : step.complete ? 'completed' : current ? 'current' : 'pending'
    const label = { failed: '未完成', completed: '已完成', current: '待覆核', pending: '未取得' }[state]
    return <li key={step.stage} className={state} aria-current={current ? 'step' : undefined}><span className="step-icon" aria-hidden="true">{failed ? <X size={13} /> : step.complete ? <Check size={13} /> : current ? <Circle size={9} /> : index + 1}</span><span><strong>{step.label}</strong><small>{label}</small></span></li>
  })}</ol>
}

export function TicketHeader({ ticket, pipeline }: { ticket: Ticket; pipeline?: AiPipelineState }) {
  return <header className="work-header">
    <div className="work-reference"><span>{ticket.id}</span><StatusBadge status={ticket.status} /><PriorityBadge priority={ticket.priority} /><span className="pii-protection" title="送往外部 AI 的工單自由文字會先經過本機個資遮罩；此標籤說明目前系統保護機制，並非歷史執行稽核"><ShieldCheck size={13} />本機個資防護</span></div>
    <h1>{ticket.subject}</h1>
    <div className="work-metadata"><span className="header-customer" title={ticket.customerEmail}>{ticket.customerName || '未提供姓名'}</span><span><Mail size={13} aria-hidden="true" />{ticket.channel}</span><time dateTime={ticket.createdAt}><Clock3 size={13} aria-hidden="true" />建立於 {formatDate(ticket.createdAt)}</time></div>
    <WorkflowStepper ticket={ticket} pipeline={pipeline} />
  </header>
}
