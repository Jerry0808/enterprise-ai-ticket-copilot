import type { Ticket } from '../types/ticket'

export type ResponseOrigin = 'manual' | 'ai_direct' | 'ai_edited'
export interface SessionReply { text: string; baseline: string; aiSource: string }
export type SessionReplies = Record<string, SessionReply>

export function replyText(ticket: Ticket, replies: SessionReplies): string {
  if (ticket.status === 'Resolved') return ticket.finalResponse
  return replies[ticket.id]?.text ?? (ticket.finalResponse || ticket.aiSuggestedReply)
}

export function editReply(ticket: Ticket, replies: SessionReplies, text: string): SessionReplies {
  const previous = replies[ticket.id]
  const aiSource = !text.trim() ? '' : previous?.aiSource ?? (ticket.finalResponse ? '' : ticket.aiSuggestedReply)
  return { ...replies, [ticket.id]: { text, baseline: previous?.baseline ?? replyText(ticket, replies), aiSource } }
}

export function replyOrigin(ticket: Ticket, replies: SessionReplies): ResponseOrigin {
  const source = replies[ticket.id]?.aiSource ?? (ticket.finalResponse ? '' : ticket.aiSuggestedReply)
  if (!source.trim()) return 'manual'
  return replyText(ticket, replies).trim() === source.trim() ? 'ai_direct' : 'ai_edited'
}

export function hasUnsavedReply(ticket: Ticket, replies: SessionReplies): boolean {
  const reply = replies[ticket.id]
  return ticket.status === 'Open' && Boolean(reply && reply.text !== reply.baseline)
}
