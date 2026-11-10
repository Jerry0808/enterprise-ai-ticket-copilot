import { lazy, Suspense } from 'react'
import { DemoAccess } from './components/DemoAccess'

// Customer intake must not download the entire agent workspace module graph.
const App = lazy(() => import('./App'))
const SupportPage = lazy(() => import('./components/SupportPage').then(module => ({ default: module.SupportPage })))

export function EntryPage() {
  return <Suspense fallback={<main className="agent-workspace-empty" role="status"><h1>正在準備工作畫面…</h1></main>}>
    {window.location.pathname.replace(/\/+$/, '') === '/support'
      ? <SupportPage /> : <DemoAccess><App /></DemoAccess>}
  </Suspense>
}
