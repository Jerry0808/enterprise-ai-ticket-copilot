import type { Ticket } from '../types/ticket'
import { operationalSummary, type CountRow } from '../utils/operationalPresentation'
import { DataNotice, DataScope, ProductPage, type DataState } from './ProductPage'

function CountChart({ title, description, rows, empty }: { title: string; description: string; rows: CountRow[]; empty: string }) {
  const max = Math.max(1, ...rows.map(row => row.count))
  const hasData = rows.some(row => row.count > 0)
  return <section className="product-panel count-chart"><div className="panel-heading"><div><h2>{title}</h2><p>{description}</p></div></div>{hasData ? <ul aria-label={`${title}，數值以件數表示`}>{rows.map(row => <li key={row.label}><div><span>{row.label}</span><strong>{row.count} 件</strong></div><div className="count-track" aria-hidden="true"><i style={{ width: `${row.count / max * 100}%` }} /></div></li>)}</ul> : <p className="chart-empty">{empty}</p>}</section>
}

export function AnalyticsPage({ tickets, ...state }: DataState & { tickets: Ticket[] }) {
  const data = operationalSummary(tickets)
  const available = !state.isLoading && !state.loadError
  return <ProductPage title="案件與輔助使用概況" description="看已保存的案件分布，不將檢索次數當成政策品質。">
    <DataNotice {...state} />
    <DataScope />
    {available && <><div className="analytics-summary"><span>全部案件 <strong>{data.total}</strong></span><span>待處理 <strong>{data.open}</strong></span><span>已結案 <strong>{data.resolved}</strong></span></div>
      {!data.total && <div className="product-empty"><h2>尚無工單可統計</h2><p>保存工單後，這裡會依實際資料顯示分布。</p></div>}
      <div className="analytics-grid">
        <div className="analytics-column">
        <CountChart title="近 7 日新進案件" description="依建立日期計算；不推測結案日期。" rows={data.days} empty="近七日沒有新進案件。" />
        <CountChart title="最終回覆來源" description="只計算已結案且有最終回覆的案件，依保存的來源旗標。" rows={data.origins} empty="尚無已保存的結案回覆；不把 AI 草稿數當成採用數。" />
        </div><div className="analytics-column">
        <CountChart title="案件通路" description="工單中的通路欄位，不代表已整合所有通路。" rows={data.channels} empty="目前沒有通路資料。" />
        <CountChart title="工單參考文件" description="每張工單每份文件／版本計一次；只看當前綁定來源，非歷次檢索總量。" rows={data.documents.slice(0, 5)} empty="尚無可讀取的 Document RAG 已保存來源。" />
        </div>
      </div>
      {data.sourceFailures > 0 && <p className="data-scope" role="status">{data.sourceFailures} 張工單來源讀取失敗，文件統計不完整。</p>}
    </>}
  </ProductPage>
}
