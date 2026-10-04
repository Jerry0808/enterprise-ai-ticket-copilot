import { AlertTriangle, BookOpen, ChevronDown, MessageSquareText, Sparkles } from 'lucide-react'
import type { Ref } from 'react'
import type { Ticket } from '../types/ticket'
import type { AiPipelineState } from '../types/ui'
import { PriorityBadge } from './TicketBadges'
import { hasAnalysis } from '../utils/ticketPresentation'

// Keyword emphasis only: preserve every character; this is not a risk detector
// or a claim that this passage is the retrieved match.
export function PolicyText({ text }: { text: string }) {
  return <>{text.split(/(不得|只有|若|應(?=先|將|引導|確認|記錄|進一步|保留|使用|提供|避免|依|遵循|採|說明|檢查|協助|執行))/g).map((part, index) =>
    /^(不得|只有|若|應)$/.test(part) ? <strong className="policy-word" key={index}>{part}</strong> : part,
  )}</>
}

export function CustomerMessage({ ticket }: { ticket: Ticket }) {
  return <section className="customer-message" aria-labelledby="customer-message-title"><div className="section-heading"><h2 id="customer-message-title"><MessageSquareText size={16} />客戶問題</h2><span>原始訊息 · 人工判斷的依據</span></div><p className="customer-body">{ticket.message}</p><div className="message-identity"><strong>{ticket.customerName || '未提供姓名'}</strong>{ticket.customerEmail && <span>{ticket.customerEmail}</span>}</div></section>
}

export function AIAnalysisPanel({ ticket, pipeline }: { ticket: Ticket; pipeline?: AiPipelineState }) {
  const available = hasAnalysis(ticket)
  const failed = pipeline?.status === 'error' && pipeline.stage === 'analysis'
  return <section className="analysis-panel" aria-labelledby="analysis-title"><div className="section-heading"><h2 id="analysis-title"><Sparkles size={16} />AI 案件摘要</h2></div><dl className="analysis-list"><div><dt>分類</dt><dd>{available ? ticket.category : '尚未取得'}</dd></div><div><dt>優先級</dt><dd>{available ? <PriorityBadge priority={ticket.priority} /> : '尚未取得'}</dd></div><div className="summary-row"><dt>摘要</dt><dd>{available ? ticket.aiSummary : pipeline?.status === 'processing' ? 'AI 工作流程執行中，結果完成後會更新。' : '尚無可用摘要，請依客戶原始訊息處理。'}</dd></div></dl>{failed && <p className="inline-warning"><AlertTriangle size={15} />AI 分析目前無法取得。工單已保存，你仍可人工處理。</p>}</section>
}

export function KnowledgeMatches({ ticket, pipeline, onRetry, isReloading, sectionRef }: { ticket: Ticket; pipeline?: AiPipelineState; onRetry: () => void; isReloading: boolean; sectionRef?: Ref<HTMLElement> }) {
  const entries = ticket.relevantKnowledge
  const failure = ticket.knowledgeLoadError || (pipeline?.status === 'error' && pipeline.stage === 'knowledge')
  const sourceStatus = ticket.knowledgeLoadError ? '目前無法讀取' : isReloading ? '載入中…' : entries.length ? `${entries.length} 筆已連結` : '尚無關聯知識'
  return <section ref={sectionRef} id="knowledge-sources" tabIndex={-1} className="knowledge-section" aria-labelledby="knowledge-title">
    {failure && <div className="inline-warning" role="status"><AlertTriangle size={15} /><span>{ticket.knowledgeLoadError ? '目前無法讀取已連結知識；不代表工單沒有知識來源。' : '知識階段未完整完成；已成功連結的來源會保留，仍可人工處理。'}</span>{ticket.knowledgeLoadError && <button className="text-button" onClick={onRetry} disabled={isReloading}>{isReloading ? '讀取中…' : '重新讀取'}</button>}</div>}
    <details className="sources-disclosure"><summary><BookOpen size={16} aria-hidden="true" /><h2 id="knowledge-title">參考來源</h2><span>{sourceStatus} · 展開核對</span><ChevronDown size={14} aria-hidden="true" /></summary>
    {entries.length ? <div className="knowledge-grid">{entries.map((entry) => <article className="knowledge-match" key={entry.id} id={entry.source_label ? `source-${entry.source_label}` : undefined} tabIndex={entry.source_label ? -1 : undefined}><details><summary><span className="source-summary"><strong>{entry.source_label && `[${entry.source_label}] `}{entry.title}</strong><span className="knowledge-meta">{entry.source_label ? <><span>v{entry.document_version} · 第 {entry.page_start}{entry.page_end !== entry.page_start ? `–${entry.page_end}` : ''} 頁</span><span>{entry.source_type === 'policy' ? '正式政策' : entry.source_type === 'sop' ? '內部作業程序' : '服務指引'}</span></> : <><span>{entry.category}</span><span>{entry.id}</span></>}</span>{entry.section_title && <span className="source-section">{entry.section_title}</span>}</span><ChevronDown size={14} aria-hidden="true" /><span className="sr-only">查看全文與適用條件</span></summary><p className="knowledge-full"><PolicyText text={entry.content} /></p></details></article>)}</div> : !failure && <div className="section-empty"><BookOpen size={20} /><div><strong>{pipeline?.status === 'processing' ? '正在準備知識來源' : '尚無已連結的知識來源'}</strong><span>{pipeline?.status === 'processing' ? '工作流程完成後，這裡會顯示實際關聯的知識。' : '不會以相同分類的文章代替實際證據；仍可人工撰寫回覆。'}</span></div></div>}
    </details>
  </section>
}
