import type { Category, KnowledgeEntry } from '../types/ticket'

const API_BASE_URL = 'http://127.0.0.1:8000'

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