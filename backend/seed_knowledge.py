from sqlmodel import Session

from database import engine
from models import KnowledgeEntry


knowledge_items = [
    KnowledgeEntry(
        id="KB-PAY-001",
        title="付款失敗排查 SOP",
        category="Payment",
        content="請先確認付款方式是否有效、卡片資訊是否正確，並請客戶稍後重新嘗試。若持續失敗，請記錄錯誤訊息並轉交付款系統支援人員。",
    ),
    KnowledgeEntry(
        id="KB-ACC-001",
        title="帳號登入與密碼重設",
        category="Account",
        content="確認客戶使用正確的登入信箱，並引導使用忘記密碼流程。若未收到重設信，請檢查垃圾郵件匣。",
    ),
    KnowledgeEntry(
        id="KB-ACC-002",
        title="Enterprise Login Troubleshooting",
        category="Account",
        content="涵蓋帳號狀態檢查、驗證方式及企業 SSO 設定後的常見登入問題與升級處理原則。",
    ),
    KnowledgeEntry(
        id="KB-PAY-002",
        title="付款錯誤訊息蒐集指南",
        category="Payment",
        content="請記錄付款時間、付款方式與畫面錯誤訊息；請勿要求客戶提供完整卡號或安全碼。",
    ),
    KnowledgeEntry(
        id="KB-TEC-001",
        title="一般技術問題排查",
        category="Technical",
        content="記錄裝置、瀏覽器版本及錯誤畫面，請客戶重新整理或重新登入。問題持續時轉交技術支援。",
    ),
    KnowledgeEntry(
        id="KB-ORD-001",
        title="訂單配送查詢流程",
        category="Order & Delivery",
        content="先確認訂單編號與物流狀態。若超過預計送達日期，向物流合作夥伴建立查詢。",
    ),
    KnowledgeEntry(
        id="KB-REF-001",
        title="退款申請處理原則",
        category="Refund",
        content="確認訂單與付款資料，說明退款資格、處理時間及原付款方式退回規則。",
    ),
    KnowledgeEntry(
        id="KB-GEN-001",
        title="一般客服回覆原則",
        category="General Inquiry",
        content="先確認客戶需求，提供明確下一步與預計處理方式；避免承諾尚未確認的完成時間。",
    ),
]
def seed_knowledge():
    with Session(engine) as session:
        created = 0
        skipped = 0

        for knowledge in knowledge_items:
            existing = session.get(KnowledgeEntry, knowledge.id)

            if existing:
                skipped += 1
                print("Skipped:", knowledge.id)
            else:
                session.add(knowledge)
                created += 1
                print("Created:", knowledge.id)

        session.commit()

        print()
        print(f"Created: {created}")
        print(f"Skipped: {skipped}")


if __name__ == "__main__":
    seed_knowledge()