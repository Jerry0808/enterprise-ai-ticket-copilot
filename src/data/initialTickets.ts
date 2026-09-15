import type { Ticket } from '../types/ticket'

export const initialTickets: Ticket[] = [
  {
    id: 'TK-1048', customerName: '林小姐', customerEmail: 'lin@example.com', subject: '帳號無法登入', message: '您好，\n\n我今天早上重設密碼，但現在還是無法登入。\n我已經試了好幾次，今天下午有一場重要的客戶簡報，需要使用系統。\n\n可以請你們盡快協助我嗎？\n\n謝謝。', channel: 'Email', createdAt: '2026-09-14T09:20:00+08:00', category: 'Account', priority: 'High', status: 'Open',
    aiSummary: '密碼重設後仍無法登入，且客戶今日有重要簡報，需要優先恢復帳號存取。', relevantKnowledge: [{ id: 'KB-ACC-001', title: '帳號登入與密碼重設', category: 'Account', content: '確認客戶使用正確的登入信箱，並引導使用忘記密碼流程。若未收到重設信，請檢查垃圾郵件匣。' }, { id: 'KB-ACC-002', title: 'Enterprise Login Troubleshooting', category: 'Account', content: '涵蓋帳號狀態檢查、驗證方式及企業 SSO 設定後的常見登入問題與升級處理原則。' }],
    aiSuggestedReply: '林小姐您好，\n\n您的帳號可能因多次登入失敗而暫時被系統鎖定。\n\n建議先等待數分鐘後，再使用新密碼重新登入。若仍無法登入，我們會立即協助升級處理，以確保您能在今日簡報前恢復存取權限。\n\n客服團隊', finalResponse: '', wasHumanEdited: false, usedAiSuggestion: false,
  },
  {
    id: 'TK-1047', customerName: '陳先生', customerEmail: 'chen@example.com', subject: '訂單還沒收到', message: '訂單已經超過預計到貨日兩天，想確認目前物流進度。', channel: 'Live Chat', createdAt: '2026-09-14T08:05:00+08:00', category: 'Order & Delivery', priority: 'Medium', status: 'Open',
    aiSummary: '訂單已逾預計送達日兩天，客戶希望確認物流進度。', relevantKnowledge: [{ id: 'KB-ORD-001', title: '訂單配送查詢流程', category: 'Order & Delivery', content: '先確認訂單編號與物流狀態。若超過預計送達日期，向物流合作夥伴建立查詢。' }],
    aiSuggestedReply: '您好，我們了解您的訂單已超過預計送達時間。請提供訂單編號，我們將立即協助查詢物流狀態。', finalResponse: '', wasHumanEdited: false, usedAiSuggestion: false,
  },
  {
    id: 'TK-1046', customerName: '張小姐', customerEmail: 'chang@example.com', subject: '詢問退款進度', message: '上週申請的退款想確認何時會入帳。', channel: 'App Message', createdAt: '2026-09-13T16:40:00+08:00', category: 'Refund', priority: 'Low', status: 'Resolved',
    aiSummary: '客戶詢問上週申請的退款入帳時間。', relevantKnowledge: [{ id: 'KB-REF-001', title: '退款申請處理原則', category: 'Refund', content: '確認訂單與付款資料，說明退款資格、處理時間及原付款方式退回規則。' }],
    aiSuggestedReply: '您好，退款通常會在 5–7 個工作天內退回原付款方式，實際入帳時間依發卡銀行為準。', finalResponse: '您好，退款通常會在 5–7 個工作天內退回原付款方式，實際入帳時間依發卡銀行為準。', wasHumanEdited: false, usedAiSuggestion: true,
  },
  {
    id: 'TK-1045', customerName: '李先生', customerEmail: 'lee@example.com', subject: '方案功能詢問', message: '請問目前專業版可以增加幾位團隊成員？', channel: 'Web Form', createdAt: '2026-09-13T11:15:00+08:00', category: 'General Inquiry', priority: 'Low', status: 'Resolved',
    aiSummary: '客戶詢問專業版可加入的團隊成員數量。', relevantKnowledge: [{ id: 'KB-GEN-001', title: '一般客服回覆原則', category: 'General Inquiry', content: '先確認客戶需求，提供明確下一步與預計處理方式；避免承諾尚未確認的完成時間。' }],
    aiSuggestedReply: '您好，專業版目前支援最多 20 位團隊成員。', finalResponse: '您好，專業版目前支援最多 20 位團隊成員。如需更高人數，也可以洽詢企業方案，謝謝。', wasHumanEdited: true, usedAiSuggestion: true,
  },
]
