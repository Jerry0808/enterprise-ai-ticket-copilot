# 企業客服 AI 工單 Copilot — 歷史展示腳本

> **Historical / Superseded / Not current implementation（歷史／已被取代／非目前實作）**。
> 本文不是目前展示操作指引。現況請讀 [CURRENT_STATE](CURRENT_STATE.md)；工程入口為 [README](../README.md)。

本腳本記錄早期實作：React frontend、FastAPI backend、SQLModel + SQLite persistence、deterministic mock AI 與 database-backed Knowledge Retrieval；不得當作目前執行流程。

## Demo Prerequisites

1. 啟動 FastAPI：

   ```powershell
   cd backend
   .\.venv\Scripts\Activate.ps1
   python -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
   ```

2. 啟動 React：

   ```powershell
   npm run dev
   ```

3. FastAPI 啟動時會自動建立資料表並執行 idempotent Knowledge seeding；不需要另外手動執行 seed script。

4. Ticket database 會保留先前 Demo 結果，因此 Dashboard 數字不一定固定。簡報時應說明指標來自目前 SQLite Ticket 資料，不要宣稱固定筆數。

## 0:00–0:35｜商業問題與產品原則

「企業客服訊息可能從電話、Email、網站表單、Live Chat、社群與 App 進來，客服需要重複理解問題、分類、判斷優先級、查 SOP 與撰寫回覆。企業客服 AI 工單 Copilot 把這些步驟整合為一個 Ticket 工作流程。」

接著說明：

> AI assists. Human decides.

「目前 AI 只提供分析與草稿；Final Response 和 Resolved 狀態一定要由客服人員確認。」

## 0:35–1:00｜Dashboard

開啟 Dashboard，說明四個指標都從 backend 載入的 Ticket array 即時計算：

- 待處理工單：`status = Open`
- 高優先案件：`status = Open` 且 `priority = High`
- 已結案：`status = Resolved`
- AI 採用率：使用 AI suggestion 的已結案件 ÷ 所有已結案件

補充：「Ticket 實際保存在 SQLite，不是 localStorage。」

## 1:00–1:40｜建立付款失敗 Ticket

1. 按「建立工單」。
2. 按「填入示範案例」。
3. 指出：
   - Customer：王先生
   - Subject：付款一直失敗
   - Channel：Web Form
4. 說明 Channel 表示來源；Payment 才是 AI 判斷的 Category。
5. 按「建立並分析」。

此時實際資料流：

```text
Form
→ Channel normalization
→ browser-side mock AI
→ FastAPI Knowledge query
→ POST Ticket
→ POST Ticket-Knowledge links
→ SQLite
```

## 1:40–2:30｜Agent Workspace 與 AI Copilot

進入 Tickets 後，用版面回答三個問題：

- 左側 Ticket Queue：「我有哪些工單？」
- 中央 Human Work Area：「客戶發生什麼事？我要如何回覆？」
- 右側 AI Copilot：「系統判斷什麼、找到什麼知識、建議怎麼處理？」

展示付款案例結果：

- Category：`Payment`
- Priority：`High`
- Summary：客戶已重複嘗試付款但失敗
- Knowledge：`KB-PAY-001` 與其他 Payment Category 結果
- Suggested handling steps：deterministic、可解釋的 UI 建議

說明目前不是 real LLM，也不是 RAG：

- AI classification 是前端 keyword rules。
- Knowledge 是 FastAPI 從 SQLite 依 Category exact match 查詢。
- 「高度相關／相關」是 UI 定性標示，不是 embedding similarity score。

## 2:30–3:20｜Human Review

1. 在中央 AI draft editor 修改一句回覆。
2. 指出「已偵測到人工修改」。
3. 說明「儲存草稿」目前只保存當次 React 工作階段，尚未寫入 backend。
4. 指出 Human Review notice：系統不會自動聯絡客戶。
5. 按「確認回覆並結案」。

說明實際結果：

- Frontend 呼叫 `POST /tickets/{id}/resolve`，只提交 `final_response`。
- Backend 保存 `final_response`，並推導 `was_human_edited` 與 `used_ai_suggestion`。
- Ticket status 改為 `resolved`。
- 目前不會真的寄出 Email 或外部訊息。

## 3:20–4:00｜Persistence Verification

1. 在左側 Queue 確認 Ticket 顯示為已解決。
2. 回 Dashboard，觀察已結案數與 AI 採用率更新。
3. 重新整理頁面。
4. 再次開啟該 Ticket，確認 Final Response 與 Resolved 狀態仍存在。

說明：「重新整理後資料由 FastAPI 從 SQLite 載入，Human Review 結果不是只存在瀏覽器記憶體。」

## 4:00–4:40｜Architecture and Scope

「目前 IMPLEMENTED 的 foundation 包含 React、FastAPI、SQLModel、SQLite、Ticket create/read/update、Knowledge database、Ticket-Knowledge relationships、自動 idempotent Knowledge seeding，以及 Human Review／Final Response／Resolved persistence。」

「仍是 PLANNED、尚未實作的項目包括 real LLM、real RAG、embedding semantic retrieval、外部 Channel integrations 與 production deployment。」

收尾再次強調：

> AI assists. Human decides.

## Project Milestones

- **2026/10/08：個人專題規劃簡報**
- **2026/10/15：個人專題成果簡報**
