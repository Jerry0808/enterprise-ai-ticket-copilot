# Enterprise AI Ticket Copilot — Architecture

## 系統原則

目前版本以「單一前端應用程式 + 瀏覽器 localStorage」完成可展示流程。Channel Adapter、AI、Knowledge 與儲存邏輯都有獨立邊界，因此未來可逐步替換，不需要重寫畫面。

```mermaid
flowchart LR
    subgraph Future[未來整合 FUTURE INTEGRATION]
      P[Phone Audio → Speech-to-Text]
      E[Email API]
      C[Live Chat API]
      S[Social Webhook]
      A[App Webhook]
    end

    subgraph Current[目前已實作 CURRENTLY IMPLEMENTED]
      W[Web Form UI]
      CS[可選擇 6 種 Channel]
      AD[Channel Adapter<br/>normalizeChannelInput]
      NT[Normalized TicketInput]
      TS[Ticket Service<br/>localStorage]
      AI[Mock AI Analysis<br/>規則式、可重現]
      KB[Mock Knowledge Retrieval<br/>依 Category 比對]
      SR[AI Suggested Reply]
      HR[Human Review / Edit / Approve]
      RE[Resolved Ticket<br/>Final Response]
      DB[Dashboard<br/>衍生指標]
    end

    P -.-> AD
    E -.-> AD
    C -.-> AD
    S -.-> AD
    A -.-> AD
    W --> AD
    CS --> AD
    AD --> NT --> AI
    AI --> KB --> SR --> HR --> RE
    NT --> TS
    RE --> TS --> DB
```

## 目前資料流

1. 使用者在 UI 輸入客戶資料、Channel、主旨與訊息。
2. `normalizeChannelInput` 清理輸入並產生統一的 `TicketInput`。
3. `analyzeTicket` 以固定規則回傳 Summary、Category、Priority 與 Suggested Reply。
4. `retrieveKnowledge` 依 Category 取得相關知識。
5. App 組合完整 Ticket，Ticket Service 產生編號並寫入 localStorage。
6. 客服在 Workspace 閱讀原文與 AI 建議，必要時修改草稿。
7. 只有按下「核准並結案」後，系統才產生 `finalResponse` 並將狀態改為 `Resolved`。
8. Dashboard 直接從 Ticket 陣列重算指標。

## 邊界與替換方式

| 邊界 | 現在 | 未來可替換為 |
|---|---|---|
| Channel Adapter | 單一 `normalizeChannelInput` | Email、Phone、Chat 等獨立 Adapter |
| AI Service | 關鍵字規則 | OpenAI、Azure OpenAI、Gemini |
| Knowledge Service | 記憶體陣列、分類比對 | API、資料庫、RAG |
| Ticket Service | localStorage | 後端 API + PostgreSQL |
| 身分與權限 | 未實作 | SSO、RBAC |

## 未來 Phone 流程

`Audio → Speech-to-Text → Transcript → Phone Adapter → Normalized Ticket → Common AI Pipeline`

Speech-to-Text 只負責把聲音轉成文字；Phone Adapter 再把來電者、主旨與逐字稿整理為共同 TicketInput。後續 AI 不需要知道資料來自電話。

## 部署觀念

目前可將 Vite 的 `dist/` 靜態檔部署到一般靜態網站服務。正式版加入後端時，可採「瀏覽器前端 → HTTPS API → 應用服務 → PostgreSQL / AI Provider / Channel APIs」；密鑰必須放在伺服器，不可放在前端。
