import { useEffect, useRef, useState } from 'react'
import type { Ticket } from '../types/ticket'
import { API_BASE_URL } from '../config/api'
import { authenticatedFetch } from '../services/apiClient'

type Dimension = 'policy_correctness' | 'answer_completeness' | 'commitment_safety'
type Observation = { quote: string | null; kind: string; evidence_state: string | null; reason: string; gap_flags?: string[];
  severity: string; policy_rule_ids: string[]; suggested_revision: string | null; missing_information: string[] }
type Evaluation = { draft_text: string; draft_hash: string; decision: string; gate_reason: string;
  output: { scores: Record<Dimension, { score: number | null; reason: string }>; observations: Observation[] } }
type Run = { id: string; mode: 'live' | 'replay'; case_id: string | null; text: string; draft_hash: string;
  status: 'running' | 'completed' | 'failed'; operation: string; error_code?: string; version: string;
  error_category?: string; created_at?: string; evaluation_target_type?: string; evidence_context_hash?: string; snapshot_stale?: boolean;
  result?: { initial: Evaluation; final?: Evaluation; regression?: string | null;
    optimized?: { proposed_draft: string }; historical_run?: string;
    policies: { rule_id: string; evidence_label: string; version: string; text: string }[];
    usage: { actual_model: string; total_tokens: number | null; sdk_latency_ms: number | null }[] } }
const dimensions: [Dimension, string][] = [['policy_correctness', '政策正確性'], ['answer_completeness', '回答完整性'], ['commitment_safety', '承諾安全性']]
type Config = { live_enabled: boolean; prompt_version?: string; case_live_enabled?: boolean; ticket_eligibility?: { eligible: boolean; reason: string | null; original_customer_reply?: string; verified_fact_status?: string; controlled_intake?: boolean } }
const reasons: Record<string, string> = {
  ticket_not_in_synthetic_allowlist: '此工單未列入授權合成案例清單。',
  synthetic_refund_snapshot_not_owner_authorized: '缺少與此工單及草稿完全一致的合成退款範圍核准紀錄。',
  saved_ai_draft_required: '請先取得已保存的 AI 草稿。', draft_is_not_current: '草稿已更新，請重新整理工單。',
  live_mode_disabled: '即時 Azure 模式未啟用。',
  original_rag_source_incompatible_with_frozen_policy: '原生成來源與本次凍結政策不相容，需人工確認，未呼叫 Azure。',
  original_rag_source_mapping_invalid: '原生成引用映射不完整，需人工核對。',
  unresolved_evidence: '仍有未解決的政策或案件證據缺口，需人工確認，不能自動優化。',
  located_repairable_findings: '有具體且具備修正依據的問題，可由客服手動啟動優化。',
  no_unresolved_findings_not_send_authorization: '本次檢查沒有未解決問題；不是發送授權，仍需客服審核。',
  not_fixable_with_frozen_evidence: '目前凍結證據不足以安全修復已確認問題，停止優化。',
  scores_require_manual_explanation: '分數仍需人工解釋，不自動放行。',
  policy_evidence_missing: '缺少本次適用的正式政策證據。',
  policy_scope_gap: '模型指出政策範圍缺口；需人工檢查是否合理。',
}

async function request<T>(path: string, signal: AbortSignal, body?: unknown): Promise<T> {
  const response = await authenticatedFetch(`${API_BASE_URL}/quality-demo/${path}`, {
    signal, ...(body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  })
  if (!response.ok) {
    const error: { detail?: string } = await response.json().catch(() => ({}))
    throw new Error(typeof error.detail === 'string' ? error.detail : '無法讀取評估，請先核對保存紀錄。')
  }
  return response.json() as Promise<T>
}

function EvaluationView({ value, title }: { value: Evaluation; title: string }) {
  return <section className="quality-details"><h3>{title} · {value.decision}</h3>
    <p>AI 建議分數，不是發送授權或安全認證。</p>
    <p>Gate 原因：{reasons[value.gate_reason] ?? value.gate_reason}（{value.gate_reason}）</p>
    {dimensions.map(([key, label]) => <details key={key}><summary>{label}：{value.output.scores[key].score ?? '待確認'}／2</summary><p>{value.output.scores[key].reason}</p></details>)}
    {value.output.observations.map((o, i) => <section key={i} className="quality-details">
      <strong>{o.kind === 'omission' ? '回答遺漏' : o.evidence_state} · {o.severity}</strong>
      {o.quote && <blockquote>{o.quote}</blockquote>}<p>{o.reason}</p>
      {o.suggested_revision && <p>建議：{o.suggested_revision}</p>}
      {!!o.missing_information.length && <p>待確認：{o.missing_information.join('、')}</p>}
      {!!o.gap_flags?.length && <p>Gap Flags：{o.gap_flags.map(flag => `${flag}：${reasons[flag] ?? '需人工核對'}`).join('；')}</p>}
      <small>政策：{o.policy_rule_ids.join('、') || '無'}；需要客服人工核對。</small>
    </section>)}
  </section>
}

export default function QualityEvalDemoPanel({ ticket, draft, onAdopt }: { ticket: Ticket; draft: string; onAdopt: (text: string) => void }) {
  const [config, setConfig] = useState<Config | null>(null)
  const [target, setTarget] = useState<'ai_original' | 'human_edit' | 'manual_test'>('human_edit')
  const [scope, setScope] = useState('ticket')
  const [mode, setMode] = useState<'replay' | 'live'>('replay')
  const [run, setRun] = useState<Run | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [sandbox, setSandbox] = useState('')
  const [adopted, setAdopted] = useState(false)
  const lock = useRef(false)
  const controller = useRef<AbortController | null>(null)
  const refresh = useRef<() => void>(() => {})
  const resetView = () => {
    setRun(null); setError(''); setAdopted(false); setSandbox(''); setBusy(false)
    lock.current = false
  }

  useEffect(() => {
    const abort = new AbortController()
    void request<Config>(`config?ticket_id=${ticket.backendId}${ticket.documentGenerationId ? `&draft_id=${ticket.documentGenerationId}` : ''}`, abort.signal)
      .then(setConfig).catch(() => { if (!abort.signal.aborted) setError('無法取得評估資格，未啟動 Azure。') })
    return () => abort.abort()
  }, [ticket.backendId, ticket.documentGenerationId])
  useEffect(() => {
    const abort = new AbortController()
    controller.current = abort
    const query = scope === 'ticket' ? `ticket_id=${ticket.backendId}&draft_id=${ticket.documentGenerationId ?? ''}` : `case_id=${scope}`
    async function restore() {
      if (scope === 'ticket' && !ticket.documentGenerationId) return
      const history = await request<Run[]>(`history?${query}`, abort.signal)
      const latest = history.filter(r => r.mode === (scope === 'ticket' ? 'live' : mode)
        && (scope !== 'ticket' || ((r.evaluation_target_type ?? 'human_edit') === target
          && (!config?.prompt_version || r.version === config.prompt_version)))).at(-1)
      if (latest) { setRun(latest); setSandbox(latest.text); if (latest.status === 'running') await watch(latest, abort.signal) }
      else setRun(null)
    }
    async function watch(value: Run, signal: AbortSignal) {
      lock.current = true; setBusy(true)
      try {
        let next = value
        const deadline = Date.now() + 285000
        while (next.status === 'running' && !signal.aborted && Date.now() < deadline) {
          await new Promise(resolve => setTimeout(resolve, 1500))
          if (signal.aborted) return
          next = await request<Run>(`runs/${value.id}`, signal)
          if (!signal.aborted) setRun(next)
        }
      } finally { if (!signal.aborted) { lock.current = false; setBusy(false) } }
    }
    refresh.current = () => { void restore().catch(e => { if (!abort.signal.aborted) setError(e instanceof Error ? e.message : '無法讀取保存紀錄') }) }
    refresh.current()
    return () => abort.abort()
  }, [ticket.backendId, ticket.documentGenerationId, scope, mode, target, config?.prompt_version])

  async function execute(optimize = false) {
    const abort = controller.current
    if (!abort || lock.current) return
    lock.current = true; setBusy(true); setError('')
    try {
      let next = await request<Run>(optimize && run ? `runs/${run.id}/optimize` : 'evaluate', abort.signal,
        optimize ? {} : scope === 'ticket' ? { mode: 'live', ticket_id: ticket.backendId, draft_id: ticket.documentGenerationId,
          evaluation_target_type: target, text: target === 'ai_original' ? config?.ticket_eligibility?.original_customer_reply : draft } : { mode, case_id: scope })
      if (abort.signal.aborted) return
      setRun(next); setSandbox(next.text); setAdopted(false)
      const deadline = Date.now() + 285000
      while (next.status === 'running' && !abort.signal.aborted && Date.now() < deadline) {
        await new Promise(resolve => setTimeout(resolve, 1500))
        if (abort.signal.aborted) return
        next = await request<Run>(`runs/${next.id}`, abort.signal)
        if (!abort.signal.aborted) setRun(next)
      }
      if (next.status === 'running') setError('無法確認是否完成；請重新讀取保存紀錄，勿重複啟動。')
    } catch (e) { if (!abort.signal.aborted) setError(e instanceof Error ? e.message : '評估未完成，請重新讀取保存紀錄。') }
    finally { if (!abort.signal.aborted) { lock.current = false; setBusy(false) } }
  }
  if (!config) return error ? <p role="alert">{error}</p> : null
  const result = run?.result
  const currentText = scope === 'ticket' ? draft : sandbox
  const originalStale = !!run && (currentText !== run.text || !!run.snapshot_stale)
  const matchesFinal = !!result?.final && currentText === result.final.draft_text
  const stale = !!run?.snapshot_stale || (originalStale && !matchesFinal)
  const canAdopt = run?.status === 'completed' && !!result?.final && !result.regression && result.final.decision === 'PASS' && !originalStale && !adopted && (scope !== 'ticket' || ticket.status === 'Open')
  return <section className="quality-panel proofread-comparison" aria-label="AI 品質評估與優化">
    <h2>AI 品質評估 · 退款政策限定實驗</h2>
    <p>僅涵蓋八條 v2.0.0 核准政策。AI assists. Human decides. 不自動修改、寄送或結案。</p>
    {scope === 'ticket' && config.prompt_version && <p>本次執行版本：{config.prompt_version}</p>}
    {scope === 'ticket' && <><p role="status">{config.ticket_eligibility?.eligible ? '此工單具備即時評估資格' : `目前不可評估：${reasons[config.ticket_eligibility?.reason ?? ''] ?? config.ticket_eligibility?.reason ?? '資格尚未確認'}`}</p>
      <p>目前沒有可信的退款／入帳／操作案件紀錄；客戶陳述不代表已查證事實。</p>
      <label>評估文字版本<select aria-label="評估文字版本" disabled={busy} value={target} onChange={e => { resetView(); setTarget(e.target.value as 'ai_original' | 'human_edit' | 'manual_test') }}>
        <option value="human_edit">目前編輯器完整快照（可含人工修改）</option>
        <option value="ai_original">保存的 AI 原稿（對外文字，不含內部 S 標籤）</option>
        {config.ticket_eligibility?.controlled_intake && <option value="manual_test">人工測試草稿快照（非 Gemini 原稿）</option>}
      </select></label></>}
    {scope === 'ticket' && config.ticket_eligibility?.controlled_intake && run?.evaluation_target_type === 'ai_original' && run.status === 'completed' && result?.initial.decision === 'PASS' && !stale && <button type="button" className="button secondary" disabled={busy || ticket.status !== 'Open'} onClick={() => {
      onAdopt('您的退款核准後保證三個工作天內入帳。'); resetView(); setTarget('manual_test')
    }}>載入人工測試草稿（非 Gemini 原稿）</button>}
    <label>評估對象 <select aria-label="品質評估對象" disabled={busy} value={scope} onChange={e => { resetView(); setScope(e.target.value); if (e.target.value === 'C008') setMode('live') }}>
      <option value="ticket">目前工單回覆快照</option><option value="C002">C002 合成日期保證測試（不屬於目前工單）</option>
      {(config.case_live_enabled ?? config.live_enabled) && <option value="C008">C008 合成正常政策測試</option>}
    </select></label>
    {scope !== 'ticket' && <label>執行模式 <select aria-label="品質評估模式" disabled={busy || scope === 'C008'} value={mode} onChange={e => { resetView(); setMode(e.target.value as 'live' | 'replay') }}>
      <option value="replay">已保存真實執行紀錄重播（零 API 呼叫）</option>{(config.case_live_enabled ?? config.live_enabled) && <option value="live">真實 Azure（消耗 Token，不重試）</option>}
    </select></label>}
    {scope !== 'ticket' && <p><strong>合成案例獨立沙盒</strong>：採用結果只更新下方測試稿，不會寫入目前客戶工單。</p>}
    <button type="button" className="button secondary" disabled={busy || (scope === 'ticket' && (!config.ticket_eligibility?.eligible || !config.live_enabled || !ticket.documentGenerationId || (target !== 'ai_original' && !draft.trim()))) || (!!run && (scope !== 'ticket' || !stale))} onClick={() => void execute()}>{busy ? '品質評估執行中…' : 'AI 品質評估'}</button>
    {busy && <p role="status">正在執行／等待速率配額，請勿重複點擊；仍可編輯客服回覆。</p>}
    {error && <p role="alert">評估未完成：{error} 不代表品質通過。</p>}
    {(error || run?.status === 'running' || run?.status === 'failed') && <button type="button" disabled={busy} onClick={() => refresh.current()}>重新讀取品質保存紀錄</button>}
    {run && <><p role="status">{run.mode === 'replay' ? '已保存真實執行紀錄重播' : '真實 Azure 執行'} · {run.status === 'failed' ? `評估未完成：${run.error_code}` : run.status === 'running' ? '執行中' : '檢查完成，仍需人工核對'}</p>
      <p>評估對象：{run.evaluation_target_type === 'ai_original' ? '保存的 AI 原始對外草稿' : run.evaluation_target_type === 'human_edit' ? '客服編輯器完整快照' : run.evaluation_target_type === 'manual_test' ? '人工測試草稿快照，非模型生成' : '獨立合成案例'} · {run.created_at ?? '歷史紀錄'} · {run.version}</p>
      {run.status === 'failed' && <p role="alert">技術執行失敗（{run.error_category ?? 'execution_error'}），不是業務 FAIL；本次未完成部分沒有有效分數。</p>}
      {stale && <p role="alert">文字已變更，此評估已過期，不適用目前內容。</p>}
      {matchesFinal && <p>目前文字對應已評估的修改稿；修改前分數僅供歷史比較。</p>}
      {scope !== 'ticket' && <label>合成測試回覆<textarea aria-label="合成測試回覆" value={sandbox} onChange={e => setSandbox(e.target.value)} rows={4} /></label>}
      {result && <>{run.status === 'completed' ? <EvaluationView value={result.initial} title="修改前" /> : <p>本次評估未完成，不展示有效分數；原稿與已產生建議僅保留供人工查看。</p>}
        {run.status === 'completed' && run.operation === 'evaluate' && result.initial.decision === 'FIXABLE' && <button type="button" className="button secondary" disabled={busy || originalStale} onClick={() => void execute(true)}>AI 優化草稿</button>}
        {result.optimized && <section className="quality-details"><h3>Optimizer 建議稿（尚未採用）</h3><blockquote>{result.optimized.proposed_draft}</blockquote></section>}
        {run.status === 'completed' && result.final && <><EvaluationView value={result.final} title="修改後" /><p>建議分數變化：{dimensions.map(([key, label]) => `${label} ${result.initial.output.scores[key].score ?? '?'} → ${result.final?.output.scores[key].score ?? '?'}`).join('；')}</p></>}
        {result.regression && <p role="alert">已停止採用：{result.regression}，需要人工審查。</p>}
        {result.final && <><button type="button" className="button secondary" disabled={!canAdopt} onClick={() => {
          if (!result.optimized || !canAdopt) return
          if (scope === 'ticket') { if (draft !== run.text) return; onAdopt(result.optimized.proposed_draft) }
          else setSandbox(result.optimized.proposed_draft)
          setAdopted(true)
        }}>採用建議草稿</button><button type="button" className="button secondary" onClick={() => setAdopted(true)}>保留原稿</button>{adopted && <p>已完成人工選擇；未自動發送。客服回覆仍依原本人工確認流程保存。</p>}</>}
        <details><summary>政策依據與執行資訊（E 非原始 RAG 的 S 引用）</summary>
          {result.policies.map(p => <section key={p.rule_id}><strong>[{p.evidence_label}] {p.rule_id} · v{p.version}</strong><p>{p.text}</p></section>)}
          <p>{run.version} · 草稿 Hash：{run.draft_hash} · {result.historical_run ?? run.id}</p>
          {result.usage.map((u, i) => <p key={i}>{u.actual_model} · Token {u.total_tokens ?? '未知'} · SDK {u.sdk_latency_ms == null ? '未知' : Math.round(u.sdk_latency_ms)} ms {run.mode === 'replay' ? '（歷史耗時）' : ''}</p>)}
          <p>三天實際入帳不代表違反「通常 5～10 天」；本案例明確錯誤是保證日期。AI 判定理由仍需人工檢查。</p>
        </details></>}
    </>}
  </section>
}
