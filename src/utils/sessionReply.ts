import type { Ticket } from '../types/ticket'

export interface SessionReply { text: string; baseline: string }
export type SessionReplies = Record<string, SessionReply>

export function replyText(ticket: Ticket, replies: SessionReplies): string {
  if (ticket.status === 'Resolved') return ticket.finalResponse
  return replies[ticket.id]?.text ?? (ticket.finalResponse || ticket.aiSuggestedReply)
}

export function editReply(ticket: Ticket, replies: SessionReplies, text: string): SessionReplies {
  return { ...replies, [ticket.id]: { text, baseline: replies[ticket.id]?.baseline ?? replyText(ticket, replies) } }
}

export function hasUnsavedReply(ticket: Ticket, replies: SessionReplies): boolean {
  const reply = replies[ticket.id]
  return ticket.status === 'Open' && Boolean(reply && reply.text !== reply.baseline)
}
