import { useRef, useState } from 'react'
import { CheckCircle2, LoaderCircle } from 'lucide-react'
import { API_BASE_URL } from '../config/api'

export function SupportPage() {
  const noSubmissionCode = import.meta.env.VITE_SUPPORT_NO_AUTH === 'true'
  const [form, setForm] = useState({ customer_name: '', customer_email: '', subject: '', description: '' })
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [uncertain, setUncertain] = useState(false)
  const [error, setError] = useState('')
  const [receipt, setReceipt] = useState('')
  const [receiptSubject, setReceiptSubject] = useState('')
  const pending = useRef(false)
  const update = (key: keyof typeof form, value: string) => setForm(current => ({ ...current, [key]: value }))
  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (pending.current || uncertain || receipt) return
    if (Object.values(form).some(value => !value.trim()) || (!noSubmissionCode && !code.trim())) {
      setError('請填寫所有必填欄位，不能只輸入空白。')
      return
    }
    pending.current = true
    setBusy(true)
    setError('')
    try {
      // Never attach agent credentials or call AI/send endpoints from this page.
      // The backend may dispatch AI only after the ticket transaction commits.
      const response = await window.fetch(`${API_BASE_URL}/support/tickets`, {
        method: 'POST', credentials: 'omit', signal: AbortSignal.timeout(20000),
        headers: { 'Content-Type': 'application/json', ...(!noSubmissionCode ? { 'X-Support-Code': code } : {}) },
        body: JSON.stringify(form),
      })
      if (!response.ok) {
        if (response.status === 401) { setError('展示提交碼不正確，請向展示人員確認。'); return }
        if (response.status === 422) { setError('欄位格式不正確，請確認 Email 與字數限制。'); return }
        if (response.status === 429) { setError('目前提交次數較多，請稍候一分鐘再試。'); return }
        throw new Error('Submission outcome unknown')
      }
      const data: unknown = await response.json()
      if (!data || typeof data !== 'object' || !('ticket_number' in data)
          || typeof data.ticket_number !== 'string' || !/^TK-\d+$/.test(data.ticket_number)) throw new Error('Invalid receipt')
      setReceipt(data.ticket_number)
      setReceiptSubject('subject' in data && typeof data.subject === 'string' ? data.subject : form.subject.trim())
    } catch {
      setUncertain(true)
      setError('目前無法確認問題是否已送出。內容仍保留，請先向展示人員確認，避免重複建立工單。')
    } finally {
      pending.current = false
      setBusy(false)
    }
  }
  return <div className="support-page">
    <header className="support-header"><strong>NovaShop</strong><span>顧客服務中心</span></header>
    <main className="support-content">
      <aside className="support-intro"><p className="eyebrow">CONTACT SUPPORT</p><h1>告訴我們，<br />您需要什麼協助。</h1>
        <p>留下您的問題與聯絡方式，客服人員將核對相關資訊後協助處理。</p>
        <div className="support-disclosure"><strong>模擬電商 · 課堂展示</strong><p>請使用合成資料，不要填寫真實個資、密碼或付款資訊。本頁不會寄送通知 Email。</p></div>
      </aside>
      <section className="support-form-panel" aria-label="聯絡客服">
        {receipt ? <div className="support-success" role="status"><CheckCircle2 size={36} /><h2>問題已成功送出</h2><p>您的工單編號</p><strong className="support-number">{receipt}</strong><p>{receiptSubject}</p><p>問題已保存，後續由客服人員核對與處理。</p><small>本展示不會實際寄送 Email。</small><button className="button secondary" onClick={() => {
          setReceipt(''); setReceiptSubject(''); setError(''); setUncertain(false)
          setForm({ customer_name: '', customer_email: '', subject: '', description: '' })
        }}>提出另一個問題</button></div>
          : <form onSubmit={submit} aria-busy={busy}>
            <h2>送出客服問題</h2><p className="support-form-hint">以下欄位皆為必填。</p>
            <fieldset disabled={busy || uncertain}>
              <div className="form-grid">
                <label htmlFor="support-name">姓名<input id="support-name" autoComplete="name" required maxLength={80} value={form.customer_name} onChange={e => update('customer_name', e.target.value)} /></label>
                <label htmlFor="support-email">Email<input id="support-email" type="email" autoComplete="email" required maxLength={254} pattern="[^\s@]+@[^\s@]+\.[^\s@]+" value={form.customer_email} onChange={e => update('customer_email', e.target.value)} /></label>
                <label className="full" htmlFor="support-subject">問題主旨<input id="support-subject" required maxLength={160} value={form.subject} onChange={e => update('subject', e.target.value)} /><small>最多 160 字</small></label>
                <label className="full" htmlFor="support-description">問題描述<textarea id="support-description" required maxLength={5000} rows={7} value={form.description} onChange={e => update('description', e.target.value)} /><small>{form.description.length} / 5,000 字</small></label>
                {!noSubmissionCode && <label className="full" htmlFor="support-code">展示提交碼<input id="support-code" type="password" autoComplete="off" required maxLength={256} value={code} onChange={e => setCode(e.target.value)} /><small>由展示人員提供；不是客服工作台登入密碼。</small></label>}
              </div>
            </fieldset>
            {error && <p className="support-error" role="alert">{error}</p>}
            <button className="button primary support-submit" disabled={busy || uncertain} type="submit">{busy && <LoaderCircle size={18} className="spin" />}{busy ? '正在送出…' : '送出問題'}</button>
          </form>}
      </section>
    </main>
    <footer className="support-footer">NovaShop 為虛構企業。AI 協助客服，人員核對後決定如何回覆。</footer>
  </div>
}
