import type { ReactNode } from 'react'

export interface DataState { isLoading: boolean; loadError: string; onRetry: () => void }

export function ProductPage({ eyebrow, title, description, action, children }: { eyebrow: string; title: string; description: string; action?: ReactNode; children: ReactNode }) {
  return <main className="product-page"><div className="product-page-inner"><header className="page-header"><div><p className="eyebrow">{eyebrow}</p><h1>{title}</h1><p>{description}</p></div>{action}</header>{children}</div></main>
}

export function DataNotice({ isLoading, loadError, onRetry }: DataState) {
  if (isLoading) return <div className="system-notice" role="status"><span className="loading-dot" />正在載入工單資料…</div>
  if (loadError) return <div className="system-notice error" role="alert"><div><strong>目前無法取得工單資料</strong><span>{loadError}</span></div><button className="button secondary" onClick={onRetry}>重新載入</button></div>
  return null
}

export function DataScope() {
  return <p className="data-scope">目前展示資料可能包含合成評估案件，不代表正式營運績效。</p>
}
