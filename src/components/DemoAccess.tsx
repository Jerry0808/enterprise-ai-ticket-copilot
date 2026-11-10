import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { API_BASE_URL } from '../config/api'
import { authenticatedFetch, clearDemoCredential, setDemoCredential } from '../services/apiClient'
import { DemoSessionContext } from '../services/demoSessionContext'

export function DemoAccess({ children }: { children: ReactNode }) {
  const [ready, setReady] = useState(import.meta.env.VITE_DEMO_AUTH !== 'true')
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [checking, setChecking] = useState(import.meta.env.VITE_DEMO_AUTH === 'true')
  const pending = useRef(false)
  useEffect(() => {
    if (import.meta.env.VITE_DEMO_AUTH !== 'true') return
    let cancelled = false
    void authenticatedFetch(`${API_BASE_URL}/demo/session`, { signal: AbortSignal.timeout(15000) })
      .then(response => { if (!cancelled) setReady(response.ok) })
      .catch(() => { if (!cancelled) setError('無法確認登入狀態，請確認本機服務後重新登入。') })
      .finally(() => { if (!cancelled) setChecking(false) })
    return () => { cancelled = true }
  }, [])
  async function submit(event: FormEvent) {
    event.preventDefault()
    if (pending.current) return
    pending.current = true; setBusy(true); setError('')
    try {
      setDemoCredential(username, password)
      const response = await authenticatedFetch(`${API_BASE_URL}/demo/session`, { method: 'POST', signal: AbortSignal.timeout(15000) })
      if (!response.ok) throw new Error('access')
      clearDemoCredential(); setPassword(''); setReady(true)
    } catch { clearDemoCredential(); setError('無法進入展示環境，請確認帳密與服務狀態。') }
    finally { pending.current = false; setBusy(false) }
  }
  async function logout() {
    if (pending.current || !window.confirm('登出會離開工作台，未送出的人工修改將遺失。是否登出？')) return
    pending.current = true; setBusy(true); setError('')
    try {
      const response = await authenticatedFetch(`${API_BASE_URL}/demo/session`, { method: 'DELETE', signal: AbortSignal.timeout(15000) })
      if (!response.ok) throw new Error('logout')
      clearDemoCredential(); setReady(false)
    } catch { setError('無法確認登出結果，請確認連線後再試；不要將此視窗交給他人。') }
    finally { pending.current = false; setBusy(false) }
  }
  if (checking) return <main className="demo-access" role="status">正在確認客服登入狀態…</main>
  if (ready) return <DemoSessionContext.Provider value={import.meta.env.VITE_DEMO_AUTH === 'true' ? { logout: () => void logout(), busy, error } : null}>{children}</DemoSessionContext.Provider>
  return <main className="demo-access"><form onSubmit={event => void submit(event)}>
    <h1>客服 Copilot 展示環境</h1><p>僅提供合成案件展示。請輸入展示存取帳密。</p>
    <label>帳號<input autoComplete="username" required value={username} onChange={event => setUsername(event.target.value)} /></label>
    <label>密碼<input type="password" autoComplete="current-password" required value={password} onChange={event => setPassword(event.target.value)} /></label>
    {error && <p role="alert">{error}</p>}<button className="button primary" disabled={busy}>{busy ? '確認中…' : '進入展示'}</button>
    <small>此為共用展示存取保護，不是企業角色權限系統。</small>
  </form></main>
}
