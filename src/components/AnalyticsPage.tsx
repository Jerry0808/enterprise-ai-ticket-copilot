import type { Ticket } from '../types/ticket'
import { operationalSummary, type CountRow } from '../utils/operationalPresentation'
import { DataNotice, DataScope, ProductPage, type DataState } from './ProductPage'

function CountChart({ title, description, rows, empty, compactSingle = false }: { title: string; description: string; rows: CountRow[]; empty: string; compactSingle?: boolean }) {
  const max = Math.max(1, ...rows.map(row => row.count))
  const hasData = rows.some(row => row.count > 0)
  const visibleRows = rows.filter(row => row.count > 0)
  const compact = compactSingle && visibleRows.length === 1
  return <section className={`product-panel count-chart ${compact ? 'compact-count' : ''}`}><div className="panel-heading"><div><h2>{title}</h2><p>{description}</p></div></div>{hasData ? <ul aria-label={`${title}，數值以件數表示`}>{visibleRows.map(row => <li key={row.label}><div><span>{row.label}</span><strong>{row.count} 件</strong></div>{!compact && <div className="count-track" aria-hidden="true"><i style={{ width: `${row.count / max * 100}%` }} /></div>}</li>)}</ul> : <p className="chart-empty">{empty}</p>}</section>
}

export function AnalyticsPage({ tickets, ...state }: DataState & { tickets: Ticket[] }) {
  const data = operationalSummary(tickets)
  const available = !state.isLoading && !state.loadError
  return <ProductPage eyebrow="客服統計" title="案件與 Copilot 使用概況" description="查看目前工單分布、回覆來源與知識使用情況。">
    <DataNotice {...state} />
    <DataScope />
    {available && <><div className="analytics-summary"><span>全部案件 <strong>{data.total}</strong></span><span>待處理 <strong>{data.open}</strong></span><span>已結案 <strong>{data.resolved}</strong></span></div>
      {!data.total && <div className="product-empty"><h2>尚無工單可統計</h2><p>保存工單後，這裡會依實際資料顯示分布。</p></div>}
      <div className="analytics-grid">
        <div className="analytics-column">
        <CountChart title="近 7 日新進案件" description={`${data.days[0].label}–${data.days[data.days.length - 1].label} · 依建立日期，僅列有案件的日期`} rows={data.days} empty="近七日沒有新進案件。" compactSingle />
        <CountChart title="最終回覆來源" description="已結案回覆的撰寫方式，不計尚未採用的草稿。" rows={data.origins} empty="尚無已結案回覆可供分析" />
        </div><div className="analytics-column">
        <CountChart title="案件通路" description="目前案件記錄的客服通路。" rows={data.channels} empty="目前沒有通路資料。" compactSingle />
        <CountChart title="工單參考文件" description="目前案件參考的文件，依件數列出前五份。" rows={data.documents.slice(0, 5)} empty="尚無已保存的文件來源。" />
        </div>
      </div>
      {data.sourceFailures > 0 && <p className="data-scope" role="status">{data.sourceFailures} 張工單來源讀取失敗，文件統計不完整。</p>}
      <details className="catalog-scope"><summary>統計範圍</summary><p>僅統計目前載入的已保存工單。文件按每張工單、每份文件／版本計一次，非歷次檢索總量，也不代表政策品質。案件通路不代表已整合所有通路。</p></details>
    </>}
  </ProductPage>
}
