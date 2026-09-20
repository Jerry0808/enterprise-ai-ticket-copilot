import type { KnowledgeEntry, Ticket } from '../types/ticket'

const API_BASE_URL = 'http://127.0.0.1:8000'

interface ApiTicket {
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
    relevantKnowledge: [],
    aiSuggestedReply: apiTicket.ai_suggested_reply,

    finalResponse: apiTicket.final_response,
    wasHumanEdited: apiTicket.was_human_edited,
    usedAiSuggestion: apiTicket.used_ai_suggestion,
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

      try {
        const relevantKnowledge =
          await getTicketKnowledgeApi(ticket.id)

        return {
          ...ticket,
          relevantKnowledge,
        }
      } catch (error) {
        console.error(
          `Failed to load knowledge for ${ticket.id}:`,
          error
        )

        return ticket
      }
    })
  )

  return tickets
}
export async function createTicketApi(input: {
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
export async function updateTicketApi(
  ticketId: string,
  input: {
    status?: string
    final_response?: string
    was_human_edited?: boolean
    used_ai_suggestion?: boolean
  }
) {
  const numericId = Number(ticketId.replace(/\D/g, ''))

  const response = await fetch(
    `${API_BASE_URL}/tickets/${numericId}`,
    {
      method: 'PATCH',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(input),
    }
  )

  if (!response.ok) {
    throw new Error(
      `Failed to update ticket: ${response.status}`
    )
  }

  const data: ApiTicket = await response.json()

  return apiTicketToTicket(data)
}
export async function analyzeTicketApi(
  ticketId: string
): Promise<Ticket> {
  const numericId = Number(ticketId.replace(/\D/g, ''))

  const response = await fetch(
    `${API_BASE_URL}/tickets/${numericId}/ai-analysis`,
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
  ticketId: string
): Promise<Ticket> {
  const numericId = Number(ticketId.replace(/\D/g, ''))

  const response = await fetch(
    `${API_BASE_URL}/tickets/${numericId}/ai-reply`,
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
  ticketId: string,
  knowledgeIds: string[]
) {
  const numericId = Number(ticketId.replace(/\D/g, ''))

  const response = await fetch(
    `${API_BASE_URL}/tickets/${numericId}/knowledge`,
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
  ticketId: string
): Promise<KnowledgeEntry[]> {
  const numericId = Number(ticketId.replace(/\D/g, ''))

  const response = await fetch(
    `${API_BASE_URL}/tickets/${numericId}/knowledge`
  )

  if (!response.ok) {
    throw new Error(
      `Failed to load ticket knowledge: ${response.status}`
    )
  }

  const data: KnowledgeEntry[] = await response.json()

  return data
}