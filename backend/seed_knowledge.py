from sqlmodel import Session

from database import engine
from models import KnowledgeEntry


knowledge_items = [
    KnowledgeEntry(
    id="KB-PAY-001",
    title="付款失敗排查 SOP",
    category="Payment",
    content=(
        "處理付款失敗時，先請客戶確認使用的付款方式仍有效，"
        "並確認輸入的付款資訊沒有明顯錯誤。"
        "若付款剛失敗，可稍後再嘗試一次，但不要要求客戶在短時間內反覆提交付款。"
        "若問題持續，應記錄付款時間、付款方式及畫面顯示的錯誤訊息，"
        "再交由付款系統支援人員進一步確認。"
        "在原因尚未確認前，不得向客戶保證付款一定會成功，"
        "也不得自行承諾特定修復時間。"
        ),
    ),
    KnowledgeEntry(
    id="KB-PAY-002",
    title="付款錯誤訊息蒐集指南",
    category="Payment",
    content=(
        "調查付款錯誤時，可蒐集付款發生時間、付款方式、"
        "畫面顯示的錯誤訊息，以及與問題相關的訂單資訊。"
        "為保護付款安全，不得要求客戶提供完整信用卡號、"
        "CVV／安全碼、PIN、一次性驗證碼或其他敏感驗證資訊。"
        "若需要辨識卡片，可僅使用安全且經系統允許的非敏感資訊，"
        "不得透過客服訊息要求完整卡片資料。"
        ),
    ),
    KnowledgeEntry(
    id="KB-ACC-001",
    title="帳號登入與密碼重設",
    category="Account",
    content=(
        "處理登入或密碼問題時，先確認客戶使用的是帳號所登記的登入信箱。"
        "若客戶忘記密碼，應引導使用忘記密碼流程重新設定。"
        "若未收到密碼重設郵件，請先檢查垃圾郵件匣或促銷郵件分類，"
        "並確認輸入的登入信箱是否正確。"
        "若客戶已完成密碼重設但仍出現 invalid credentials 或無法登入，"
        "不要持續要求客戶重複重設密碼，應進一步依帳號狀態與驗證方式排查。"
        "不得要求客戶提供目前密碼或任何驗證碼。"
        ),
    ),
    KnowledgeEntry(
    id="KB-ACC-002",
    title="Enterprise Login Troubleshooting",
    category="Account",
    content=(
        "若客戶在完成密碼重設後仍無法登入，需確認帳號狀態與目前使用的驗證方式。"
        "若企業帳號使用 SSO，客戶應透過組織指定的 SSO 登入入口與驗證方式登入；"
        "一般密碼重設不一定會變更企業 SSO 的登入憑證。"
        "若無法確認客戶是否使用 SSO、帳號狀態異常，或問題在完成基本排查後仍持續，"
        "應交由人工支援進一步確認。"
        "在帳號狀態尚未確認前，不得向客戶保證帳號已解鎖、已恢復存取權，"
        "也不得承諾特定完成時間。"
        ),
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
        content=(
            "退款申請需先確認訂單編號、商品問題描述與原付款方式。"
            "商品若有損壞、缺件或收到錯誤商品，可提交退款申請，但退款資格必須經客服人工確認，"
            "不得在審核完成前向客戶保證退款一定核准。"
            "如需確認商品問題，可請客戶提供必要的問題說明或照片。"
            "不得要求客戶提供完整信用卡號或安全碼。"
            "退款核准後，款項退回原付款方式。"
            "退款核准後的處理時間通常為 5 至 10 個工作天。"
            "若目前資訊不足以判斷退款資格，應告知客戶需要進一步人工確認，"
            "不得自行承諾退款結果或縮短處理時間。"
),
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
        updated = 0
        unchanged = 0

        for knowledge in knowledge_items:
            existing = session.get(
                KnowledgeEntry,
                knowledge.id,
            )

            if not existing:
                session.add(knowledge)
                created += 1
                print("Created:", knowledge.id)
                continue

            has_changes = False

            for field in ("title", "category", "content"):
                new_value = getattr(knowledge, field)

                if getattr(existing, field) != new_value:
                    setattr(existing, field, new_value)
                    has_changes = True

            if has_changes:
                session.add(existing)
                updated += 1
                print("Updated:", knowledge.id)
            else:
                unchanged += 1
                print("Unchanged:", knowledge.id)

        session.commit()

        print()
        print(f"Created: {created}")
        print(f"Updated: {updated}")
        print(f"Unchanged: {unchanged}")


if __name__ == "__main__":
    seed_knowledge()