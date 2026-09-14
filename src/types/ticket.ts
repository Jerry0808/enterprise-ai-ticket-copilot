export const CHANNELS = ['Phone', 'Email', 'Web Form', 'Live Chat', 'Social', 'App Message'] as const
export const CATEGORIES = ['Payment', 'Account', 'Technical', 'Order & Delivery', 'Refund', 'General Inquiry', 'Other'] as const
export const PRIORITIES = ['High', 'Medium', 'Low'] as const

export type Channel = (typeof CHANNELS)[number]
export type Category = (typeof CATEGORIES)[number]
export type Priority = (typeof PRIORITIES)[number]
export type TicketStatus = 'Open' | 'Resolved'

export interface KnowledgeEntry {
  id: string
  title: string
  category: Category
  content: string
}

export interface TicketInput {
  customerName: string
  customerEmail: string
  subject: string
  message: string
  channel: Channel
}

export interface Ticket extends TicketInput {
  id: string
  createdAt: string
  category: Category
  priority: Priority
  status: TicketStatus
  aiSummary: string
  relevantKnowledge: KnowledgeEntry[]
  aiSuggestedReply: string
  finalResponse: string
  wasHumanEdited: boolean
  usedAiSuggestion: boolean
}
