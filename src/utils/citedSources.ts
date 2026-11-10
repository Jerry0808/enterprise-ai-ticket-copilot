import type { KnowledgeEntry, Ticket } from '../types/ticket'

// Keep retrieval candidates intact; derive references from this draft's labels.
// A citation records model attribution, not proof that the claim is correct.
export function citedSources(ticket: Ticket): KnowledgeEntry[] {
  if (!ticket.documentRagMode) return ticket.relevantKnowledge
  const labels = new Set((ticket.documentInternalReply ?? '').match(/\[S\d+\]/g)?.map(label => label.slice(1, -1)) ?? [])
  const seen = new Set<string>()
  return ticket.relevantKnowledge.filter(source => {
    const label = source.source_label
    if (!label || !labels.has(label) || seen.has(label)) return false
    seen.add(label)
    return true
  })
}
