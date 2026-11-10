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
  source_label?: string
  document_version?: string
  section_title?: string
  page_start?: number
  page_end?: number
  source_type?: 'policy' | 'sop' | 'reference'
}

export interface SemanticKnowledgeResult {
  rank: number
  kb_id: string
  title: string
  category: Category
  similarity: number
}

export interface SemanticKnowledgeResponse {
  ticket_id: number
  results: SemanticKnowledgeResult[]
}

export type AiWorkflowStageStatus = 'succeeded' | 'failed' | 'skipped'

export interface AiWorkflowStageResult {
  status: AiWorkflowStageStatus
  detail: string | null
}

export interface AiWorkflowRetrievalResult extends AiWorkflowStageResult {
  knowledge_ids: string[]
}

export interface TicketAiWorkflowResponse {
  ticket_id: number
  analysis: AiWorkflowStageResult
  retrieval: AiWorkflowRetrievalResult
  reply: AiWorkflowStageResult
}

export interface TicketInput {
  customerName: string
  customerEmail: string
  subject: string
  message: string
  channel: Channel
}

export interface Ticket extends TicketInput {
  aiDraftStatus?: 'pending' | 'running' | 'ready' | 'failed' | 'unknown'
  demoSubmission?: boolean
  documentInternalReply?: string
  documentGenerationId?: string
  documentRetrievalRunId?: string
  documentRagMode?: boolean
  knowledgeLoadError?: boolean
  backendId: number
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
  emailDeliverySubmitted: boolean
  emailDeliverySubmittedAt: string | null
}
