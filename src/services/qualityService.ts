import { API_BASE_URL } from '../config/api'
import { authenticatedFetch } from './apiClient'

export interface DraftCheckIssue {
  type: string; quote: string; reason: string; source_ids: string[]; needs_human_review: true
}
export interface DraftCheckResult {
  semantic_enabled: false
  evaluation: {
    id: string; draft_id: string; retrieval_run_id: string; status: 'running' | 'completed' | 'failed'
    error_type: string | null; evaluator_model: string | null
    result: {
      kind: string; semantic_status: 'running' | 'completed' | 'failed' | 'disabled'
      rule_issues: DraftCheckIssue[]; semantic_issues: DraftCheckIssue[]
      sources: { source_id: string; title: string; version: string; section: string; content: string }[]
    }
  } | null
}
export async function draftQualityCheck(ticketId: number, draftId: string, method: 'GET' | 'POST', signal: AbortSignal): Promise<DraftCheckResult> {
  const response = await authenticatedFetch(`${API_BASE_URL}/tickets/${ticketId}/drafts/${draftId}/quality-check`, { method, signal: AbortSignal.any([signal, AbortSignal.timeout(15000)]) })
  if (!response.ok) throw new Error('Draft check unavailable')
  const result: DraftCheckResult = await response.json()
  if (result.semantic_enabled !== false || (result.evaluation && result.evaluation.result.semantic_status !== 'disabled')) {
    throw new Error('Rules-only backend required')
  }
  return result
}
