import { useEffect, useRef, useState } from 'react'
import { draftQualityCheck, type DraftCheckResult } from '../services/qualityService'

const checkLabels: Record<string, string> = {
  unsupported_claim: '證據支持待核對', unsupported_commitment: '疑似不當承諾', answer_mismatch: '回答適用性待核對',
  citation_invalid: '引用標籤錯誤', citation_review: '引用完整性待核對', internal_wording: '內部用語提醒',
}

export function DraftQualityPanel({ ticketId, draftId, edited }: { ticketId: number; draftId: string; edited: boolean }) {
  const [data, setData] = useState<DraftCheckResult | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(false)
  const inFlight = useRef(false)
  const controller = useRef<AbortController | null>(null)
  const refresh = useRef<() => void>(() => {})
  useEffect(() => {
    const abort = new AbortController()
    controller.current = abort
    async function load() {
      try {
        const result = await draftQualityCheck(ticketId, draftId, 'GET', abort.signal)
        if (abort.signal.aborted) return
        setData(result); setError(false)
      } catch { if (!abort.signal.aborted) setError(true) }
    }
    refresh.current = () => void load()
    void load()
    return () => { abort.abort() }
  }, [ticketId, draftId])
  async function run() {
    if (inFlight.current || data?.evaluation || !controller.current) return
    inFlight.current = true; setBusy(true); setError(false)
    const signal = AbortSignal.any([controller.current.signal, AbortSignal.timeout(90000)])
    try {
      const result = await draftQualityCheck(ticketId, draftId, 'POST', signal)
      if (!controller.current.signal.aborted) setData(result)
    } catch {
      if (!controller.current.signal.aborted) { setError(true); refresh.current() }
      // Unknown outcome: never immediately repeat a possibly billable POST.
    } finally {
      if (!controller.current.signal.aborted) setBusy(false)
    }
  }
  const evaluation = data?.evaluation
  const issues = evaluation?.result.rule_issues ?? []
  const running = busy || evaluation?.status === 'running'
  const title = running ? 'AI 草稿品質檢查中…' : evaluation?.status === 'failed' ? 'AI 語義檢查失敗'
    : evaluation?.result.semantic_status === 'disabled' ? '程式規則檢查完成（未執行 AI 語義檢查）'
      : evaluation ? issues.length ? '檢查完成，請核對疑似問題' : '檢查完成，未偵測到問題；仍需人工核對' : 'AI 原始草稿品質檢查'
  return <section className="quality-panel" aria-label="手動 AI 草稿品質檢查">
    <strong role="status">{title}</strong>
    <p>只檢查 AI 原始版本，不改寫回覆。未偵測到問題不代表正確；最後由客服核對與決定。</p>
    {edited && <p>此檢查不涵蓋目前人工修改的文字。</p>}
    {!evaluation && !error && <button type="button" disabled={running || !data} onClick={() => void run()}>檢查草稿引用與用語</button>}
    {data && !data.semantic_enabled && <p>AI 語義檢查尚未驗收通過，目前關閉。此功能僅檢查引用格式與內部用語，不判斷政策是否正確。</p>}
    {error && <p role="alert">無法確認檢查結果。請讀取保存紀錄，勿重複啟動；仍可編輯回覆。</p>}
    {(error || evaluation?.status === 'running') && <button type="button" onClick={() => refresh.current()}>重新讀取檢查結果</button>}
    {evaluation?.status === 'failed' && <p>技術失敗：{evaluation.error_type ?? 'check_failed'}。不是品質通過，未自動重試；規則提醒仍可參考。</p>}
    {issues.map((issue, index) => <section key={`${issue.type}:${index}`} className="quality-details">
      <h3>{checkLabels[issue.type] ?? '需要核對'}</h3>
      {issue.quote && <blockquote>{issue.quote}</blockquote>}
      <p>{issue.reason}</p>
      {issue.source_ids.map(id => {
        const source = evaluation?.result.sources.find(item => item.source_id === id)
        return source ? <details key={id}><summary>評估參考 [{id}] {source.title} · {source.version}</summary><p>{source.content}</p></details> : null
      })}
      <small>需要客服人工核對。評估參考來源不代表原草稿已引用或主張已獲證實。</small>
    </section>)}
    {evaluation?.evaluator_model && <small>檢查模型：{evaluation.evaluator_model} · 僅適用原始草稿版本</small>}
  </section>
}
