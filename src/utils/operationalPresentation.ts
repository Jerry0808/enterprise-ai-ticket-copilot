import type { Ticket } from '../types/ticket'

export interface CountRow { label: string; count: number }

export const needsReview = (ticket: Ticket) => ticket.status === 'Open' && Boolean(ticket.aiSuggestedReply.trim())

export function workQueue(tickets: Ticket[]) {
  return tickets.filter(ticket => ticket.status === 'Open').sort((a, b) =>
    Number(needsReview(b)) - Number(needsReview(a)) || Date.parse(b.createdAt) - Date.parse(a.createdAt))
}

// These are loaded-record summaries, not backend approval states or quality metrics.
export function operationalSummary(tickets: Ticket[], now = new Date()) {
  const days = Array.from({ length: 7 }, (_, index) => {
    const date = new Date(now)
    date.setHours(0, 0, 0, 0)
    date.setDate(date.getDate() - 6 + index)
    const end = new Date(date)
    end.setDate(end.getDate() + 1)
    return { label: `${date.getMonth() + 1}/${date.getDate()}`, count: tickets.filter(ticket => {
      const timestamp = Date.parse(ticket.createdAt)
      return timestamp >= date.getTime() && timestamp < end.getTime() && timestamp <= now.getTime()
    }).length }
  })
  const channels = new Map<string, number>()
  const documents = new Map<string, number>()
  const origins = { manual: 0, direct: 0, edited: 0 }
  for (const ticket of tickets) {
    channels.set(ticket.channel, (channels.get(ticket.channel) || 0) + 1)
    if (ticket.status === 'Resolved' && ticket.finalResponse.trim()) {
      if (!ticket.usedAiSuggestion) origins.manual++
      else if (ticket.wasHumanEdited) origins.edited++
      else origins.direct++
    }
    // Count each document/version once per bound ticket, not each chunk or all historical runs.
    if (ticket.documentRagMode && !ticket.knowledgeLoadError) {
      const seen = new Set(ticket.relevantKnowledge.map(source => `${source.title} · v${source.document_version || '未提供版本'}`))
      for (const key of seen) documents.set(key, (documents.get(key) || 0) + 1)
    }
  }
  const countRows = (map: Map<string, number>) => [...map].map(([label, count]) => ({ label, count })).sort((a, b) => b.count - a.count || a.label.localeCompare(b.label, 'zh-TW'))
  return {
    total: tickets.length,
    open: tickets.filter(ticket => ticket.status === 'Open').length,
    review: tickets.filter(needsReview).length,
    resolved: tickets.filter(ticket => ticket.status === 'Resolved').length,
    recent: days.reduce((sum, day) => sum + day.count, 0),
    days, channels: countRows(channels), documents: countRows(documents),
    origins: [
      { label: '完全人工', count: origins.manual },
      { label: 'AI 草稿直接採用', count: origins.direct },
      { label: 'AI 草稿經人工修改', count: origins.edited },
    ],
    sourceFailures: tickets.filter(ticket => ticket.knowledgeLoadError).length,
  }
}

export function relativeTime(value: string) {
  const minutes = Math.max(0, Math.floor((Date.now() - Date.parse(value)) / 60000))
  return minutes < 1 ? '剛剛' : minutes < 60 ? `${minutes} 分鐘前` : minutes < 1440 ? `${Math.floor(minutes / 60)} 小時前` : `${Math.floor(minutes / 1440)} 天前`
}
