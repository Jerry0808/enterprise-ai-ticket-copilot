import type { Channel, TicketInput } from '../types/ticket'

export interface RawChannelInput {
  customerName?: string
  customerEmail?: string
  subject?: string
  message?: string
}

// Adapters keep channel-specific formats outside the common ticket workflow.
export function normalizeChannelInput(channel: Channel, input: RawChannelInput): TicketInput {
  return {
    customerName: input.customerName?.trim() || '匿名客戶',
    customerEmail: input.customerEmail?.trim() || '',
    subject: input.subject?.trim() || '未命名問題',
    message: input.message?.trim() || '',
    channel,
  }
}
