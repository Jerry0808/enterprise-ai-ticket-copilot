import { useEffect, useRef, useState } from 'react'
import { LoaderCircle, X } from 'lucide-react'
import { CHANNELS, type Channel, type TicketInput } from '../types/ticket'

interface Props {
  onClose: () => void
  onCreate: (input: TicketInput) => Promise<void>
}

const demoInput: TicketInput = {
  customerName: '林先生',
  customerEmail: 'demo.customer@example.com',
  subject: '退款核准後仍未收到退款',
  message: '您好，我的訂單已經收到退款核准通知，\n目前已經第 8 個工作天，\n但信用卡帳單上還沒有看到退款。\n\n請問大約還需要多久才能收到退款？',
  channel: 'Web Form',
}

export function CreateTicketModal({ onClose, onCreate }: Props) {
  const [form, setForm] = useState<TicketInput>({ customerName: '', customerEmail: '', subject: '', message: '', channel: 'Web Form' })
  const [error, setError] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)
  const submitting = useRef(false)
  const dialogRef = useRef<HTMLElement>(null)
  const returnFocus = useRef(document.activeElement instanceof HTMLElement ? document.activeElement : null)

  useEffect(() => {
    dialogRef.current?.querySelector<HTMLInputElement>('input')?.focus()
    const previousFocus = returnFocus.current
    return () => previousFocus?.focus()
  }, [])

  const update = (field: keyof TicketInput, value: string) => setForm((current) => ({ ...current, [field]: value }))

  const submit = async (event: React.FormEvent) => {
  event.preventDefault()

  if (submitting.current) {
    return
  }

  if (!form.subject.trim() || !form.message.trim()) {
    setError('請填寫主旨與客戶訊息，不能只輸入空白。')
    dialogRef.current?.querySelector<HTMLElement>(!form.subject.trim() ? '#create-subject' : '#create-message')?.focus()
    return
  }

  setError('')
  submitting.current = true
  setIsSubmitting(true)

  try {
    await onCreate(form)
    onClose()
  } catch (error) {
    console.error('Failed to create ticket:', error)
    setError('建立工單失敗，請稍後再試。')
    setIsSubmitting(false)
    submitting.current = false
  }
}

  return (
    <div className="modal-backdrop" role="presentation" onMouseDown={(event) => {
  if (
    !isSubmitting &&
    event.target === event.currentTarget
  ) {
    onClose()
  }
}}>
      <section ref={dialogRef} className="modal create-ticket-modal" role="dialog" aria-modal="true" aria-labelledby="create-ticket-title" aria-describedby="create-ticket-description" aria-busy={isSubmitting} onKeyDown={(event) => {
        if (event.key === 'Escape' && !isSubmitting) { event.preventDefault(); onClose() }
        if (event.key !== 'Tab') return
        const focusable = dialogRef.current?.querySelectorAll<HTMLElement>('button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled)')
        if (!focusable?.length) return
        const first = focusable[0]
        const last = focusable[focusable.length - 1]
        if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus() }
        else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus() }
      }}>
        <div className="modal-header">
          <div>
            <p className="eyebrow">客服案件</p>
            <h2 id="create-ticket-title">建立新工單</h2>
            <p id="create-ticket-description">手動新增客服案件，建立後直接進入工作台處理。</p>
          </div>
          <button
  className="icon-button"
  onClick={onClose}
  aria-label="關閉"
  disabled={isSubmitting}
>
  <X size={20} />
</button>
        </div>

        <form onSubmit={submit}>
          <div className="create-form-body">
            <fieldset><legend>客戶資訊 <small>選填</small></legend><div className="form-grid">
              <label htmlFor="create-name">客戶姓名<input id="create-name" disabled={isSubmitting} value={form.customerName} onChange={(e) => update('customerName', e.target.value)} placeholder="例如：王先生" /></label>
              <label htmlFor="create-email">客戶 Email<input id="create-email" disabled={isSubmitting} type="email" value={form.customerEmail} onChange={(e) => update('customerEmail', e.target.value)} placeholder="name@example.com" /></label>
            </div></fieldset>
            <fieldset><legend>案件內容 <small>* 必填</small></legend><div className="form-grid">
              <label className="full" htmlFor="create-channel">案件來源<span aria-hidden="true">*</span><select id="create-channel" disabled={isSubmitting} required aria-describedby="create-channel-help" value={form.channel} onChange={(e) => update('channel', e.target.value as Channel)}>{CHANNELS.map((channel) => <option key={channel}>{channel}</option>)}</select><small id="create-channel-help">記錄案件原本來自哪個客服通路，非連線匯入。</small></label>
              <label className="full" htmlFor="create-subject">主旨<span aria-hidden="true">*</span><input id="create-subject" required disabled={isSubmitting} aria-invalid={Boolean(error && !form.subject.trim())} aria-describedby={error ? 'create-error' : undefined} value={form.subject} onChange={(e) => update('subject', e.target.value)} placeholder="簡短描述客戶問題" /></label>
              <label className="full" htmlFor="create-message">客戶訊息<span aria-hidden="true">*</span><textarea id="create-message" required disabled={isSubmitting} aria-invalid={Boolean(error && !form.message.trim())} aria-describedby={error ? 'create-error' : undefined} rows={3} value={form.message} onChange={(e) => update('message', e.target.value)} placeholder="貼上或輸入客戶的原始訊息…" /></label>
            </div></fieldset>
            {error && <p id="create-error" className="form-error" role="alert">{error}</p>}
          </div>
          <div className="modal-actions">
            <div><button
  type="button"
  className="button secondary"
  onClick={onClose}
  disabled={isSubmitting}
>
  取消
</button><button
  className="button primary"
  type="submit"
  disabled={isSubmitting}
>
  {isSubmitting && <LoaderCircle className="spin" size={16} />}
  {isSubmitting ? '建立工單中…' : '建立並開啟'}
</button></div>
            <button type="button" className="text-button create-demo-utility" disabled={isSubmitting} onClick={() => { setForm(demoInput); setError('') }}>載入示範資料</button>
          </div>
        </form>
      </section>
    </div>
  )
}
