import { Check, Circle, Clock3, Mail, ShieldCheck, X } from 'lucide-react'
import type { Ticket } from '../types/ticket'
import type { AiPipelineState } from '../types/ui'
import { PriorityBadge, StatusBadge } from './TicketBadges'
import { formatDate } from '../utils/ticketPresentation'

function WorkflowStepper({ ticket, pipeline }: { ticket: Ticket; pipeline?: AiPipelineState }) {
  const steps = [
    { label: '知識已檢索', pending: ticket.knowledgeLoadError ? '來源讀取失敗' : '尚無關聯知識', stage: 'knowledge', complete: ticket.relevantKnowledge.length > 0 && !ticket.knowledgeLoadError },
    { label: '草稿已產生', pending: '尚未產生草稿', stage: 'reply', complete: Boolean(ticket.aiSuggestedReply.trim()) },
    { label: '已結案', pending: '待人工核對', stage: 'review', complete: ticket.status === 'Resolved' },
  ]
  return <ol className="ticket-workflow" aria-label="知識、草稿與人工處理狀態">{steps.map((step) => {
    // The single workflow request doesn't stream stage events. Never invent progress.
    const failed = pipeline?.status === 'error' && pipeline.stage === step.stage
    const current = step.stage === 'review' && !step.complete
    const state = failed ? 'failed' : step.complete ? 'completed' : current ? 'current' : 'pending'
    return <li key={step.stage} className={state}><span className="step-icon" aria-hidden="true">{failed ? <X size={13} /> : step.complete ? <Check size={13} /> : <Circle size={11} />}</span><strong>{failed ? `${step.stage === 'knowledge' ? '知識' : '草稿'}未完成` : step.complete ? step.label : step.pending}</strong></li>
  })}</ol>
}

export function TicketHeader({ ticket, pipeline }: { ticket: Ticket; pipeline?: AiPipelineState }) {
  return <header className="work-header">
    <div className="work-reference"><span>{ticket.id}</span><StatusBadge status={ticket.status} />{ticket.priority !== 'Medium' && <PriorityBadge priority={ticket.priority} />}<span className="pii-protection" title="送往外部 AI 的工單自由文字會先經過本機個資遮罩；此標籤說明目前系統保護機制，並非歷史執行稽核"><ShieldCheck size={13} />本機個資防護</span></div>
    <h1>{ticket.subject}</h1>
    <div className="work-metadata"><span className="header-customer" title={ticket.customerEmail}>{ticket.customerName || '未提供姓名'}</span><span><Mail size={13} aria-hidden="true" />{ticket.channel}</span><time dateTime={ticket.createdAt}><Clock3 size={13} aria-hidden="true" />建立於 {formatDate(ticket.createdAt)}</time></div>
    <WorkflowStepper ticket={ticket} pipeline={pipeline} />
  </header>
}
