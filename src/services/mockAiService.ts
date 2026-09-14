import type { Category, Priority, TicketInput } from '../types/ticket'

export interface AiAnalysis {
  summary: string
  category: Category
  priority: Priority
  suggestedReply: string
}

const containsAny = (text: string, words: string[]) => words.some((word) => text.includes(word))

export function analyzeTicket(ticket: TicketInput): AiAnalysis {
  const text = `${ticket.subject} ${ticket.message}`.toLowerCase()
  const isPayment = containsAny(text, ['付款', '支付', 'payment', '信用卡'])
  const category: Category = isPayment
    ? 'Payment'
    : containsAny(text, ['登入', '密碼', '帳號', 'login', 'password'])
      ? 'Account'
      : containsAny(text, ['錯誤', '當機', '不能用', 'error', 'crash'])
        ? 'Technical'
        : containsAny(text, ['物流', '配送', '出貨', 'delivery', 'shipping'])
          ? 'Order & Delivery'
          : containsAny(text, ['退款', '退費', 'refund'])
            ? 'Refund'
            : 'General Inquiry'

  const priority: Priority = containsAny(text, ['非常急', '緊急', '無法', '一直失敗', 'urgent']) ? 'High' : 'Medium'

  if (isPayment) {
    return {
      summary: '客戶已嘗試付款三次但持續失敗，希望盡快取得協助。',
      category,
      priority,
      suggestedReply: '您好，了解您已多次嘗試付款但仍無法完成。\n\n建議您先確認付款方式及卡片資訊是否正確，並稍後重新嘗試付款。\n\n若問題持續發生，請提供畫面上的錯誤訊息，我們可以進一步協助確認付款系統狀況。\n\n謝謝。',
    }
  }

  return {
    summary: `客戶「${ticket.customerName}」反映「${ticket.subject}」，需要客服人員進一步協助。`,
    category,
    priority,
    suggestedReply: `您好 ${ticket.customerName}，\n\n我們已收到您關於「${ticket.subject}」的訊息，客服團隊正在確認相關狀況。若需要其他資訊，我們會再與您聯繫。\n\n謝謝您的耐心等候。`,
  }
}
