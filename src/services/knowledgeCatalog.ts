import corpusUrl from '../../backend/knowledge_corpus/novashop/canonical_documents.json?url'
import manifestUrl from '../../output/pdf/novashop-canonical-v2.0.0-accepted/manifest.json?url'
import type corpusData from '../../backend/knowledge_corpus/novashop/canonical_documents.json'
import type manifestData from '../../output/pdf/novashop-canonical-v2.0.0-accepted/manifest.json'

export interface CatalogSection { key: string; title: string; pageStart: number; pageEnd: number; paragraphs: string[] }
export interface CatalogDocument { key: string; title: string; authority: string; version: string; filename: string; pdfUrl: string; pageCount: number; sections: CatalogSection[] }

export const authorityLabel = (type: string) => type === 'policy' ? '正式政策' : type === 'sop' ? '內部作業程序' : type === 'reference' ? '服務指引' : '未提供來源層級'

// Read the exact frozen corpus and manifest; do not create another copy of policy wording.
// This catalogue is a build-time snapshot, NOT a live DB activation/status endpoint.
export async function loadKnowledgeCatalog(): Promise<CatalogDocument[]> {
  // Fetch static assets so a failed load can be retried without reloading the editor/session.
  const [corpusResponse, manifestResponse] = await Promise.all([fetch(corpusUrl), fetch(manifestUrl)])
  if (!corpusResponse.ok || !manifestResponse.ok) throw new Error('Frozen catalogue unavailable')
  const corpus: typeof corpusData = await corpusResponse.json()
  const manifest: typeof manifestData = await manifestResponse.json()
  const pdfs = import.meta.glob<string>('../../output/pdf/novashop-canonical-v2.0.0-accepted/*.pdf', { query: '?url', import: 'default', eager: true })
  return corpus.documents.map(document => {
    const metadata = manifest.documents.find(item => item.document_key === document.document_key)
    const pdfUrl = pdfs[`../../output/pdf/novashop-canonical-v2.0.0-accepted/${document.filename}`]
    if (!metadata || !pdfUrl || manifest.version !== corpus.corpus_version) throw new Error('Frozen catalogue metadata unavailable')
    const sections = document.sections.map(section => {
      const page = metadata.sections.find(item => item.section_key === section.section_key)
      if (!page) throw new Error('Frozen section metadata unavailable')
      return { key: section.section_key, title: section.title, pageStart: page.page_start, pageEnd: page.page_end, paragraphs: section.paragraphs.map(paragraph => paragraph.text) }
    })
    return { key: document.document_key, title: document.title, authority: document.document_type, version: corpus.corpus_version, filename: document.filename, pdfUrl, pageCount: metadata.page_count, sections }
  })
}
