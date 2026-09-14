import { initialTickets } from '../data/initialTickets'
import type { Ticket } from '../types/ticket'

const STORAGE_KEY = 'relay-ticket-copilot-v1'

function isTicketArray(value: unknown): value is Ticket[] {
  return Array.isArray(value) && value.every((item) => item && typeof item === 'object' && 'id' in item && 'status' in item)
}

export function loadTickets(): Ticket[] {
  try {
    const saved = localStorage.getItem(STORAGE_KEY)
    if (!saved) return initialTickets
    const parsed: unknown = JSON.parse(saved)
    return isTicketArray(parsed) ? parsed : initialTickets
  } catch {
    // A damaged browser value should not block the demo.
    return initialTickets
  }
}

export function saveTickets(tickets: Ticket[]): void {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(tickets))
}

export function nextTicketId(tickets: Ticket[]): string {
  const largestId = tickets.reduce((largest, ticket) => Math.max(largest, Number(ticket.id.replace(/\D/g, '')) || 0), 1000)
  return `TK-${largestId + 1}`
}
