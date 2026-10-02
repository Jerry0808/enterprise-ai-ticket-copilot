import type { Ticket } from '../types/ticket'

export const hasAnalysis = (ticket: Ticket) => Boolean(ticket.aiSummary.trim()) && ticket.aiSummary !== 'AI 分析暫時無法取得，請人工閱讀原始訊息。'

const dateFormatter = new Intl.DateTimeFormat('zh-TW', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
export const formatDate = (value: string) => dateFormatter.format(new Date(value))
