import type { Category, KnowledgeEntry } from '../types/ticket'
import { API_BASE_URL } from '../config/api'

export async function fetchKnowledge(
  category: Category
): Promise<KnowledgeEntry[]> {
  const response = await fetch(
    `${API_BASE_URL}/knowledge?category=${encodeURIComponent(category)}`
  )

  if (!response.ok) {
    throw new Error(
      `Failed to load knowledge: ${response.status}`
    )
  }

  const data: KnowledgeEntry[] = await response.json()

  return data
}
import { authenticatedFetch as fetch } from './apiClient'
