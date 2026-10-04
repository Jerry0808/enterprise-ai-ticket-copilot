import { useEffect, useState } from 'react'
import { BookOpen, ExternalLink } from 'lucide-react'
import { authorityLabel, loadKnowledgeCatalog, type CatalogDocument } from '../services/knowledgeCatalog'
import { ProductPage } from './ProductPage'

export function KnowledgePage() {
  const [documents, setDocuments] = useState<CatalogDocument[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(false)
  const [reload, setReload] = useState(0)
  useEffect(() => {
    let cancelled = false
    loadKnowledgeCatalog().then(result => { if (!cancelled) { setDocuments(result); setLoading(false) } }).catch(() => { if (!cancelled) { setError(true); setLoading(false) } })
    return () => { cancelled = true }
  }, [reload])
  return <ProductPage eyebrow="企業知識" title="企業知識庫" description="查看 AI 回覆使用的正式政策、作業程序與服務指引。">
    <p className="authority-order">來源層級：正式政策 → 內部作業程序 → 服務指引</p>
    {loading ? <div className="system-notice" role="status">正在載入知識文件…</div> : error ? <div className="system-notice error" role="alert"><strong>無法讀取知識文件，請重新讀取。</strong><button className="button secondary" onClick={() => { setLoading(true); setError(false); setReload(value => value + 1) }}>重新讀取</button></div> : <KnowledgeCatalog documents={documents} />}
    <details className="catalog-scope"><summary>關於文件版本</summary><p>此頁提供展示版本的唯讀文件，不是即時啟用清單。每張工單實際採用的版本，請查看該份回覆的參考來源。</p></details>
  </ProductPage>
}

export function KnowledgeCatalog({ documents }: { documents: CatalogDocument[] }) {
  return <><div className="catalog-summary"><strong>{documents.length} 份正式文件</strong><span>{documents.reduce((count, document) => count + document.sections.length, 0)} 個可檢索章節</span><span>唯讀</span></div>
    {!documents.length && <div className="product-empty"><h2>目前沒有可檢視的知識文件</h2><p>工單已保存的參考來源仍可在工作台查看。</p></div>}
    <div className="document-list">{documents.map(document => <details className="document-item" key={document.key}><summary><BookOpen size={18} aria-hidden="true" /><div><strong>{document.title}</strong><span>{authorityLabel(document.authority)} · v{document.version} · {document.sections.length} 章節 · {document.pageCount} 頁</span></div><span className="document-open-hint">檢視章節</span></summary><div className="document-detail"><div className="document-file"><span>{document.filename}</span><a className="text-button" href={document.pdfUrl} target="_blank" rel="noopener noreferrer">開啟來源 PDF <ExternalLink size={14} /><span className="sr-only">（新分頁）</span></a></div>{document.sections.map(section => <details className="catalog-section" key={section.key}><summary><strong>{section.title}</strong><span>第 {section.pageStart}{section.pageEnd !== section.pageStart ? `–${section.pageEnd}` : ''} 頁</span></summary><div>{section.paragraphs.map((text, index) => <p key={index}>{text}</p>)}</div></details>)}</div></details>)}</div>
  </>
}
