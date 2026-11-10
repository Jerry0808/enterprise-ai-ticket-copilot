import { useContext, useState, type ReactNode } from 'react'
import { DemoSessionContext } from '../services/demoSessionContext'
import { BarChart3, BookOpen, Headphones, LayoutDashboard, Menu, PanelLeftClose, PanelLeftOpen, Ticket, UserRound, X } from 'lucide-react'

export type ProductView = 'dashboard' | 'tickets' | 'knowledge' | 'analytics'

interface Props {
  children: ReactNode
  view: ProductView
  navigate: (view: ProductView) => void
  sidebarOpen: boolean
  setSidebarOpen: (open: boolean) => void
}

const navigation = [
  { id: 'dashboard', label: '儀表板', icon: LayoutDashboard },
  { id: 'tickets', label: '工單工作台', icon: Ticket },
  { id: 'knowledge', label: '知識庫', icon: BookOpen },
  { id: 'analytics', label: '統計', icon: BarChart3 },
] as const

export function AppShell({ children, view, navigate, sidebarOpen, setSidebarOpen }: Props) {
  const [collapsed, setCollapsed] = useState(false)
  const session = useContext(DemoSessionContext)
  return <div className={`app-shell ${collapsed ? 'nav-collapsed' : ''}`}>
    <a className="skip-link" href="#main-content">跳至主要內容</a>
    <button className="mobile-menu" onClick={() => setSidebarOpen(!sidebarOpen)} aria-label={sidebarOpen ? '關閉選單' : '開啟選單'} aria-expanded={sidebarOpen} aria-controls="global-sidebar">{sidebarOpen ? <X size={20} /> : <Menu size={20} />}</button>
    {sidebarOpen && <button className="nav-backdrop" aria-label="關閉導覽選單" onClick={() => setSidebarOpen(false)} />}
    <aside id="global-sidebar" className={`sidebar ${sidebarOpen ? 'open' : ''}`} aria-label="產品導覽">
      <button className="brand" onClick={() => navigate('dashboard')} aria-label="返回客服營運總覽" title="企業客服 AI 工單 Copilot">
        <span className="brand-mark"><Headphones size={20} /></span>
        <span className="brand-copy"><strong>Ticket Copilot</strong><small>企業客服 AI 工單</small></span>
      </button>
      <div className="nav-label">工作空間</div>
      <nav aria-label="主要導覽">{navigation.map(({ id, label, icon: Icon }) => <button key={id} className={view === id ? 'active' : ''} aria-label={label} aria-current={view === id ? 'page' : undefined} onClick={() => navigate(id)} title={label}><Icon size={18} /><span>{label}</span></button>)}</nav>
      <div className="sidebar-bottom">
        {session && <>{session.error && <p role="alert">{session.error}</p>}<button className="demo-logout" disabled={session.busy} onClick={session.logout}>登出客服</button></>}
        <button className="collapse-nav" onClick={() => setCollapsed(!collapsed)} aria-label={collapsed ? '展開導覽' : '收合導覽'} aria-expanded={!collapsed} title={collapsed ? '展開導覽' : '收合導覽'}>{collapsed ? <PanelLeftOpen size={18} /> : <PanelLeftClose size={18} />}<span>收合導覽</span></button>
        <div className="agent" aria-label="展示工作階段"><span><UserRound size={18} /></span><div><strong>客服人員</strong><small>{session ? '展示工作階段 · 已登入' : import.meta.env.VITE_SUPPORT_NO_AUTH === 'true' ? '本機展示 · 免登入' : '展示工作階段 · 未啟用登入'}</small></div></div>
      </div>
    </aside>
    <div id="main-content" className="content-shell" tabIndex={-1}>{children}</div>
  </div>
}
