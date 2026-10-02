// Development-only fixture. Uses production components, no API calls or database.
import { useCallback, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { AppShell } from '../../src/components/AppShell'
import { TicketWorkspace } from '../../src/components/TicketWorkspace'
import { useGuardedNavigation } from '../../src/hooks/useGuardedNavigation'
import { editReply, hasUnsavedReply, type SessionReplies } from '../../src/utils/sessionReply'
import type { Ticket } from '../../src/types/ticket'
import type { AiPipelineState } from '../../src/types/ui'
import '../../src/styles.css'

const base: Ticket = { backendId: 901, id: 'TEST-FAQ', customerName: '合成測試客戶', customerEmail: 'synthetic@example.com', subject: '常見問題：如何重設密碼', message: '請問如何重設密碼？', channel: 'Email', createdAt: '2026-10-01T00:00:00Z', category: 'Account', priority: 'Low', status: 'Open', aiSummary: '客戶詢問密碼重設方式', aiSuggestedReply: '您好，請使用登入頁面的忘記密碼功能。\n\n若未收到郵件，請先確認信箱與垃圾郵件匣。謝謝。', finalResponse: '', usedAiSuggestion: false, wasHumanEdited: false, emailDeliverySubmitted: false, emailDeliverySubmittedAt: null, relevantKnowledge: [{ id: 'TEST-KB-1', title: '測試用密碼重設規則', category: 'Account', content: '若忘記密碼，應使用忘記密碼流程。不得索取密碼或驗證碼。' }] }
const samples: Ticket[] = [base,
  { ...base, backendId: 902, id: 'TEST-SOP', subject: 'SOP：重設後仍無法登入', message: '完成重設後仍被鎖定，我使用企業登入。', aiSummary: '重設後無法登入，需確認企業驗證方式', relevantKnowledge: [{ ...base.relevantKnowledge[0], content: '若企業帳號使用 SSO，應使用組織指定入口。只有確認異常後才轉交支援。不得宣稱帳號已解鎖。' }] },
  { ...base, backendId: 903, id: 'TEST-INSUFFICIENT', subject: '資訊不足：還是不能登入', message: '我還是不能登入，請幫忙。', aiSummary: '', aiSuggestedReply: '', relevantKnowledge: [] },
  { ...base, backendId: 904, id: 'TEST-RISK', subject: '高風險：退款與期限', priority: 'High', category: 'Refund', message: '信用卡重複扣款，客服說已退款，但款項仍未入帳。請保證今天退款。', aiSuggestedReply: '您好，為協助確認退款狀況，請提供退款處理日期與原付款方式。\n\n如確認超過正式處理期間仍未入帳，才進一步轉交付款支援。謝謝。', relevantKnowledge: [{ id: 'TEST-KB-2', title: '測試用退款條件', category: 'Refund', content: '應先確認退款處理日期、金額與原付款方式。若超過正式處理期間仍未入帳，才轉交付款支援。不得保證入帳日期或補償。' }] },
]

export function Fixture() {
  const [selected, setSelected] = useState(base)
  const [replies, setReplies] = useState<SessionReplies>({})
  const [search, setSearch] = useState('')
  const [filter, setFilter] = useState<'All' | 'Open' | 'Resolved' | 'High'>('All')
  const [mode, setMode] = useState('normal')
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [lateDraft, setLateDraft] = useState(false)
  const onRouteChange = useCallback(() => {
    const id = new URLSearchParams(window.location.search).get('case')
    setSelected(samples.find((item) => item.id === id) || base)
  }, [])
  const navigate = useGuardedNavigation(hasUnsavedReply(selected, replies), samples.some((item) => hasUnsavedReply(item, replies)), onRouteChange)
  const value = { ...selected,
    knowledgeLoadError: mode === 'knowledge-error',
    ...(lateDraft ? { aiSuggestedReply: '晚到的 AI 草稿，不應覆蓋人工輸入。' } : {}),
    ...(mode === 'long' ? { message: Array(30).fill('合成長信：已完成基本排查，仍需核對原始事實。').join('\n\n'), aiSuggestedReply: Array(30).fill('合成長草稿：請人工核對適用條件。').join('\n\n'), relevantKnowledge: [{ ...base.relevantKnowledge[0], content: Array(30).fill('若條件成立才執行；不得承諾未有依據的期限。').join('\n') }] } : {}),
  }
  const pipeline: Record<string, AiPipelineState> = mode === 'loading' ? { [value.id]: { stage: 'analysis', status: 'processing', message: '模擬 AI 尚未完成，仍可人工處理。' } } : mode === 'reply-error' ? { [value.id]: { stage: 'reply', status: 'error', message: 'AI 草稿失敗；知識保留，仍可人工處理。' } } : {}
  return <>
    <div style={{ position: 'fixed', top: 4, right: 8, zIndex: 100, background: '#fff', border: '1px solid #ccc', fontSize: 11 }}>
      <label>僅測試合成資料（無 API） <select aria-label="測試狀態" value={mode} onChange={(event) => setMode(event.target.value)}><option value="normal">正常</option><option value="loading">AI 載入</option><option value="reply-error">AI 草稿失敗</option><option value="knowledge-error">知識讀取失敗</option><option value="long">長文字</option></select></label>
      <button onClick={() => setLateDraft(true)}>模擬晚到草稿</button>
    </div>
    <AppShell view="tickets" navigate={() => {}} sidebarOpen={sidebarOpen} setSidebarOpen={setSidebarOpen}>
      <TicketWorkspace tickets={samples} selectedTicket={value} search={search} statusFilter={filter} onSearchChange={setSearch} onFilterChange={setFilter} onSelectTicket={(item) => { const accepted = navigate(`/tests/frontend/workspace-fixture.html?case=${item.id}`); if (accepted) setLateDraft(false); return accepted }} onCreate={() => {}} onResolve={async () => { throw new Error('Test fixture never sends or resolves') }} onRetry={() => setMode('normal')} isLoading={false} loadError="" aiPipelineStates={pipeline} sessionReplies={replies} onEditReply={(item, text) => setReplies((current) => editReply(item, current, text))} />
    </AppShell>
  </>
}
createRoot(document.getElementById('root')!).render(<Fixture />)
