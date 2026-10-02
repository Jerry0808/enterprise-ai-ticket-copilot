import { useEffect, useRef, useState } from 'react'
import { LoaderCircle, X } from 'lucide-react'
import { CHANNELS, type Channel, type TicketInput } from '../types/ticket'

interface Props {
  onClose: () => void
  onCreate: (input: TicketInput) => Promise<void>
}

const demoInput: TicketInput = {
  customerName: '王先生',
  customerEmail: 'wang@example.com',
  subject: '付款一直失敗',
  message: '今天付款一直失敗，我已經試了三次，非常急，請問該怎麼處理？',
  channel: 'Web Form',
}

export function CreateTicketModal({ onClose, onCreate }: Props) {
  const [form, setForm] = useState<TicketInput>({ customerName: '', customerEmail: '', subject: '', message: '', channel: 'Web Form' })
  const [error, setError] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)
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

  if (isSubmitting) {
    return
  }

  if (
    !form.customerName.trim() ||
    !form.subject.trim() ||
    !form.message.trim()
  ) {
    setError('請填寫客戶姓名、主旨與客戶訊息。')
    return
  }

  setError('')
  setIsSubmitting(true)

  try {
    await onCreate(form)
    onClose()
  } catch (error) {
    console.error('Failed to create ticket:', error)
    setError('建立工單失敗，請稍後再試。')
    setIsSubmitting(false)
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
      <section ref={dialogRef} className="modal" role="dialog" aria-modal="true" aria-labelledby="create-ticket-title" aria-busy={isSubmitting} onKeyDown={(event) => {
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
            <p className="eyebrow">建立客服工單</p>
            <h2 id="create-ticket-title">建立新工單</h2>
            <p>所有來源都會轉成相同的 Ticket 格式。</p>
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
          <div className="form-grid">
            <label>客戶姓名<span>*</span><input value={form.customerName} onChange={(e) => update('customerName', e.target.value)} placeholder="例如：王先生" autoFocus /></label>
            <label>客戶 Email<input type="email" value={form.customerEmail} onChange={(e) => update('customerEmail', e.target.value)} placeholder="name@company.com" /></label>
            <label className="full">來源 Channel<span>*</span><select value={form.channel} onChange={(e) => update('channel', e.target.value as Channel)}>{CHANNELS.map((channel) => <option key={channel}>{channel}</option>)}</select></label>
            <label className="full">主旨<span>*</span><input value={form.subject} onChange={(e) => update('subject', e.target.value)} placeholder="簡短描述客戶問題" /></label>
            <label className="full">客戶訊息<span>*</span><textarea rows={5} value={form.message} onChange={(e) => update('message', e.target.value)} placeholder="貼上或輸入客戶的原始訊息…" /></label>
          </div>
          {error && <p className="form-error" role="alert">{error}</p>}
          <div className="modal-actions">
            <button
  type="button"
  className="text-button"
  disabled={isSubmitting}
  onClick={() => {
    setForm(demoInput)
    setError('')
  }}
>
  填入示範案例
</button>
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
  {isSubmitting ? '建立工單中…' : '建立並分析'}
</button></div>
          </div>
        </form>
      </section>
    </div>
  )
}
