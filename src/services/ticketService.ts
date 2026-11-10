import type {
  KnowledgeEntry,
  SemanticKnowledgeResponse,
  Ticket,
  TicketAiWorkflowResponse,
} from '../types/ticket'
import { API_BASE_URL } from '../config/api'
import type { ResponseOrigin } from '../utils/sessionReply'
import { normalizeAiReplyNewlines } from '../utils/aiReplyFormatting'
import { authenticatedFetch as fetch } from './apiClient'

interface ApiTicket {
  ai_draft_status?: Ticket['aiDraftStatus'] | null
  demo_submission?: boolean
  document_context?: {
    mode: 'document'
    internal_reply: string | null
    generation_id: string | null
    retrieval_run_id: string | null
    sources: KnowledgeEntry[]
  } | null
  id: number

  customer_name: string
  customer_email: string

  subject: string
  description: string
  channel: string

  category: string
  priority: string
  status: string

  ai_summary: string
  ai_suggested_reply: string

  final_response: string
  was_human_edited: boolean
  used_ai_suggestion: boolean

  email_delivery_submitted: boolean
  email_delivery_submitted_at: string | null

  created_at: string
}

function normalizeChannel(channel: string): Ticket['channel'] {
  const value = channel.toLowerCase().trim()

  const map: Record<string, Ticket['channel']> = {
    phone: 'Phone',
    email: 'Email',
    web: 'Web Form',
    'web form': 'Web Form',
    'live chat': 'Live Chat',
    live_chat: 'Live Chat',
    social: 'Social',
    app: 'App Message',
    'app message': 'App Message',
  }

  return map[value] ?? 'Web Form'
}

function normalizePriority(priority: string): Ticket['priority'] {
  switch (priority.toLowerCase()) {
    case 'high':
      return 'High'
    case 'low':
      return 'Low'
    default:
      return 'Medium'
  }
}

function normalizeStatus(status: string): Ticket['status'] {
  return status.toLowerCase() === 'resolved'
    ? 'Resolved'
    : 'Open'
}

function apiTicketToTicket(apiTicket: ApiTicket): Ticket {
  return {
    aiDraftStatus: apiTicket.ai_draft_status ?? undefined,
    demoSubmission: apiTicket.demo_submission ?? false,
    ...(apiTicket.document_context ? {
      documentInternalReply: normalizeAiReplyNewlines(apiTicket.document_context.internal_reply ?? ''),
      documentGenerationId: apiTicket.document_context.generation_id ?? '',
      documentRetrievalRunId: apiTicket.document_context.retrieval_run_id ?? '',
      documentRagMode: true,
    } : {}),
    backendId: apiTicket.id,
    id: `TK-${String(apiTicket.id).padStart(4, '0')}`,

    customerName: apiTicket.customer_name,
    customerEmail: apiTicket.customer_email,

    subject: apiTicket.subject,
    message: apiTicket.description,
    channel: normalizeChannel(apiTicket.channel),

    createdAt: apiTicket.created_at,

    category: apiTicket.category as Ticket['category'],
    priority: normalizePriority(apiTicket.priority),
    status: normalizeStatus(apiTicket.status),

    aiSummary: apiTicket.ai_summary,
    relevantKnowledge: apiTicket.document_context?.sources ?? [],
    aiSuggestedReply: normalizeAiReplyNewlines(apiTicket.ai_suggested_reply),

    finalResponse: apiTicket.final_response,
    wasHumanEdited: apiTicket.was_human_edited,
    usedAiSuggestion: apiTicket.used_ai_suggestion,
    emailDeliverySubmitted: apiTicket.email_delivery_submitted,
    emailDeliverySubmittedAt: apiTicket.email_delivery_submitted_at,
  }
}

export async function loadTickets(): Promise<Ticket[]> {
  const response = await fetch(`${API_BASE_URL}/tickets`)

  if (!response.ok) {
    throw new Error(
      `Failed to load tickets: ${response.status}`
    )
  }

  const data: ApiTicket[] = await response.json()

  const tickets = await Promise.all(
    data.map(async (apiTicket) => {
      const ticket = apiTicketToTicket(apiTicket)
      if (apiTicket.document_context) return ticket

      try {
        const relevantKnowledge =
          await getTicketKnowledgeApi(ticket.backendId)

        return {
          ...ticket,
          relevantKnowledge,
        }
      } catch (error) {
        console.error(
          `Failed to load knowledge for ${ticket.id}:`,
          error
        )

        return { ...ticket, knowledgeLoadError: true }
      }
    })
  )

  return tickets
}

export async function getTicketApi(backendId: number): Promise<Ticket> {
  const response = await fetch(`${API_BASE_URL}/tickets/${backendId}`, { signal: AbortSignal.timeout(15000) })

  if (!response.ok) {
    throw new Error(`Failed to load ticket: ${response.status}`)
  }

  const data: ApiTicket = await response.json()
  return apiTicketToTicket(data)
}
export async function createTicketApi(input: {
  customer_name: string
  customer_email: string

  subject: string
  description: string
  channel: string
}) {
  const response = await fetch(`${API_BASE_URL}/tickets`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(input),
  })

  if (!response.ok) {
    throw new Error(`Failed to create ticket: ${response.status}`)
  }

  const data: ApiTicket = await response.json()

  return apiTicketToTicket(data)
}
export async function resolveTicketApi(
  backendId: number,
  finalResponse: string,
  responseOrigin?: ResponseOrigin,
) {
  const response = await fetch(
    `${API_BASE_URL}/tickets/${backendId}/resolve`,
    {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        final_response: finalResponse,
        response_origin: responseOrigin,
      }),
    }
  )

  if (!response.ok) {
    throw new Error(
      `Failed to resolve ticket: ${response.status}`
    )
  }

  const data: ApiTicket = await response.json()

  return apiTicketToTicket(data)
}

export class EmailSendError extends Error {
  constructor(public readonly outcome: 'rejected' | 'uncertain') {
    super(outcome === 'uncertain' ? 'Email submission requires manual verification' : 'Email was not submitted')
  }
}

export async function simulateSendApi(backendId: number, finalResponse: string, responseOrigin: ResponseOrigin) {
  const response = await fetch(`${API_BASE_URL}/tickets/${backendId}/demo-send`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ final_response: finalResponse, response_origin: responseOrigin }),
  })
  if (!response.ok) throw new Error('Simulated submission failed')
  return apiTicketToTicket(await response.json())
}

export async function sendEmailReplyAndResolveApi(
  backendId: number,
  finalResponse: string,
  responseOrigin?: ResponseOrigin,
) {
  let response: Response
  try { response = await fetch(
    `${API_BASE_URL}/tickets/${backendId}/email/send-and-resolve`,
    {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        final_response: finalResponse,
        response_origin: responseOrigin,
      }),
    }
  ) } catch { throw new EmailSendError('uncertain') }

  if (!response.ok) {
    const payload: unknown = await response.json().catch(() => null)
    const detail = payload && typeof payload === 'object' && 'detail' in payload ? payload.detail : null
    const code = detail && typeof detail === 'object' && 'code' in detail ? detail.code : null
    const rejected = code === 'email_not_submitted'
      || [400, 404, 409, 422].includes(response.status)
    throw new EmailSendError(rejected ? 'rejected' : 'uncertain')
  }

  try {
    const data: { ticket: ApiTicket } = await response.json()
    return apiTicketToTicket(data.ticket)
  } catch { throw new EmailSendError('uncertain') }
}
export async function analyzeTicketApi(
  backendId: number
): Promise<Ticket> {
  const response = await fetch(
    `${API_BASE_URL}/tickets/${backendId}/ai-analysis`,
    {
      method: 'POST',
    }
  )

  if (!response.ok) {
    throw new Error(
      `Failed to analyze ticket: ${response.status}`
    )
  }

  const data: ApiTicket = await response.json()

  return apiTicketToTicket(data)
}
export async function generateSuggestedReplyApi(
  backendId: number
): Promise<Ticket> {
  const response = await fetch(
    `${API_BASE_URL}/tickets/${backendId}/ai-reply`,
    {
      method: 'POST',
    }
  )

  if (!response.ok) {
    throw new Error(
      `Failed to generate suggested reply: ${response.status}`
    )
  }

  const data: ApiTicket = await response.json()

  return apiTicketToTicket(data)
}
export async function linkTicketKnowledgeApi(
  backendId: number,
  knowledgeIds: string[]
) {
  const response = await fetch(
    `${API_BASE_URL}/tickets/${backendId}/knowledge`,
    {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        knowledge_ids: knowledgeIds,
      }),
    }
  )

  if (!response.ok) {
    throw new Error(
      `Failed to link ticket knowledge: ${response.status}`
    )
  }

  return response.json()
}
export async function getTicketKnowledgeApi(
  backendId: number
): Promise<KnowledgeEntry[]> {
  const response = await fetch(
    `${API_BASE_URL}/tickets/${backendId}/knowledge`
  )

  if (!response.ok) {
    throw new Error(
      `Failed to load ticket knowledge: ${response.status}`
    )
  }

  const data: KnowledgeEntry[] = await response.json()

  return data
}

export async function retrieveSemanticKnowledgeApi(
  backendId: number
): Promise<SemanticKnowledgeResponse> {
  const response = await fetch(
    `${API_BASE_URL}/tickets/${backendId}/knowledge/retrieve`,
    {
      method: 'POST',
    }
  )

  if (!response.ok) {
    throw new Error(
      `Failed to retrieve semantic knowledge: ${response.status}`
    )
  }

  const data: SemanticKnowledgeResponse = await response.json()

  return data
}

export class AiWorkflowRequestError extends Error {
  constructor(public readonly retryAllowed: boolean) {
    super('AI workflow request could not be confirmed')
  }
}

export async function runTicketAiWorkflowApi(
  backendId: number
): Promise<TicketAiWorkflowResponse> {
  let response: Response
  try { response = await fetch(
    `${API_BASE_URL}/tickets/${backendId}/ai-workflow`,
    { method: 'POST', signal: AbortSignal.timeout(180000) }
  ) } catch { throw new AiWorkflowRequestError(false) }

  if (!response.ok) {
    throw new AiWorkflowRequestError([400, 404, 409, 422, 503].includes(response.status))
  }

  try { return await response.json() } catch { throw new AiWorkflowRequestError(false) }
}
