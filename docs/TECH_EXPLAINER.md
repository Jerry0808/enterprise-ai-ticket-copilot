# Enterprise AI Ticket Copilot — 技術解說

## 1. Product Overview

Enterprise AI Ticket Copilot（企業客服工單智慧整合與 AI 回覆輔助系統）是一個客服人員工作台。它把不同客服來源的內容整理成統一工單，再協助客服理解問題、找出相關知識並產生回覆草稿。AI 是副駕駛；客服人員仍要閱讀、修改與核准最終回覆。

## 2. Business Problem

企業的電話、Email、網站表單、聊天與社群訊息常分散在不同工具。客服需要重複讀訊息、分類、判斷急迫性、查 SOP 與寫回覆。本產品用統一 Ticket 串起這些步驟，讓工作可追蹤、可衡量，也避免 AI 未經人員確認就對外回覆。

## 3. End-to-End Flow

`Channel → Normalized Ticket → AI Analysis → Knowledge Retrieval → Suggested Reply → Human Review → Resolved`

目前真正可操作的流程：建立工單、選來源、執行 deterministic mock 分析、取得 mock 知識、編輯草稿、人工核准、結案、更新 Dashboard，以及重新整理後保留資料。

## 4. Architecture

```mermaid
flowchart TD
  UI[React UI] --> AD[Channel Adapter]
  AD --> T[Normalized TicketInput]
  T --> AI[Mock AI Service]
  AI --> K[Knowledge Service]
  K --> W[Ticket Workspace]
  W --> H{Human approves?}
  H -- 尚未 --> W
  H -- 是 --> R[Final Response + Resolved]
  T --> S[Ticket Service / localStorage]
  R --> S
  S --> D[Dashboard Metrics]
```

主要模組：

- UI components：顯示資料並接收使用者操作。
- Channel Adapter：把來源格式轉成共同 `TicketInput`。
- Mock AI Service：封裝目前的規則式分析。
- Knowledge Service：依分類取得 SOP。
- Ticket Service：集中處理編號、讀取與保存。
- App：協調整體流程與應用程式狀態。

## 5. Technology Map

| 技術 | 是什麼 | 為何使用／解決什麼 | 沒有它會怎樣 |
|---|---|---|---|
| React | 元件式 UI 函式庫 | 讓列表、Modal、Workspace 隨 state 更新 | 必須手動操作 DOM，流程較難維護 |
| TypeScript | 有型別的 JavaScript | 固定 Ticket 欄位與業務值，提早發現錯誤 | 欄位拼錯通常要到執行時才發現 |
| Vite | 前端開發與建置工具 | 快速啟動開發伺服器並輸出最佳化靜態檔 | 需要自行配置繁瑣的編譯與打包流程 |
| localStorage | 瀏覽器內建鍵值儲存 | 不需後端即可在重新整理後保留 Demo 資料 | 重新整理頁面會失去新增與結案結果 |
| lucide-react | 輕量圖示元件 | 提高導覽與狀態的可讀性 | 功能仍可用，但視覺辨識較弱 |
| ESLint | 靜態程式碼檢查 | 找出常見錯誤並維持基本一致性 | 部分問題只能靠人工 review 發現 |

CSS 為專案自寫，不依賴大型 UI framework，降低依賴與解釋成本。

## 6. File Map

| 檔案 | 責任 |
|---|---|
| `src/App.tsx` | 導覽、Ticket state、建立／結案流程、Dashboard 指標與列表 |
| `src/components/CreateTicketModal.tsx` | 建立工單表單、必填驗證與 Demo 資料 |
| `src/components/TicketWorkspace.tsx` | 三欄 Agent Workspace：工單佇列、人工回覆區、AI Copilot 與人工核准 |
| `src/types/ticket.ts` | Ticket、TicketInput、Knowledge 與固定業務值 |
| `src/services/channelAdapterService.ts` | 將不同 Channel 輸入正規化 |
| `src/services/mockAiService.ts` | 可替換的 AI 邊界與 deterministic mock 規則 |
| `src/services/knowledgeService.ts` | 小型 mock 知識庫與分類檢索 |
| `src/services/ticketService.ts` | localStorage 讀寫、錯誤 fallback 與 Ticket ID |
| `src/data/initialTickets.ts` | 初始展示資料 |
| `src/styles.css` | Dashboard、Workspace、Modal 與響應式視覺 |

## 7. Core Data Model

`TicketInput` 是所有 Adapter 必須產生的共同輸入：客戶姓名、Email、主旨、訊息與 Channel。

完整 `Ticket` 再加入：

- `id`, `createdAt`：識別與建立時間。
- `category`, `priority`, `status`：營運分類。
- `aiSummary`, `aiSuggestedReply`：AI 輸出。
- `relevantKnowledge`：相關 SOP 陣列。
- `finalResponse`：人工核准後才存在的最終回覆。
- `wasHumanEdited`：最終回覆是否不同於 AI 草稿。
- `usedAiSuggestion`：此結案是否採用了 AI 回覆流程，用於 AI 採用率。

Channel 是「從哪裡來」；Category 是「發生什麼問題」。兩者不可混用。

## 8. Core Functions

### `normalizeChannelInput(channel, input)`

- Input：來源 Channel 與可能不完整的來源欄位。
- Processing：去除前後空白，補上易懂的預設值。
- Output：統一 `TicketInput`。
- Reason：後續 AI 與儲存不應知道外部平台的不同格式。

### `analyzeTicket(ticket)`

- Input：`TicketInput`。
- Processing：以關鍵字判斷分類與優先級；付款案例回傳指定內容。
- Output：Summary、Category、Priority、Suggested Reply。
- Reason：建立可被真實 LLM 替換的服務邊界。

### `retrieveKnowledge(category)`

- Input：Category。
- Processing：在 mock knowledge base 找相同分類。
- Output：最多兩筆 `KnowledgeEntry`。
- Reason：示範分析結果如何連接內部 SOP。

### `loadTickets()` / `saveTickets(tickets)`

- Input：localStorage 字串或 Ticket 陣列。
- Processing：JSON 轉換與最小格式驗證；壞資料時使用初始資料。
- Output：可用 Ticket 陣列／保存結果。
- Reason：隔離持久化，避免 UI 到處直接存取 localStorage。

### `resolveTicket(ticketId, finalResponse)`

- Input：Ticket ID 與人工確認的文字。
- Processing：保存 finalResponse、計算是否人工修改、記錄 AI 使用、改為 Resolved。
- Output：更新後 Ticket state，接著自動持久化。
- Reason：集中 Human-in-the-loop 的核心商業規則。

## 9. Important Code Walkthrough

### 建立 Ticket

`App.tsx` 的 `createTicket` 依序 normalize、analyze、retrieve knowledge，最後才組成完整 Ticket。AI 或 Knowledge 發生例外時使用安全 fallback，畫面仍可讓客服人工處理。

### 人工修改判定

Workspace 以 `draft.trim() !== ticket.aiSuggestedReply.trim()` 即時顯示修改狀態；核准時再把結果寫入 `wasHumanEdited`。這避免把單純檢視草稿誤算成人工編輯。

### 衍生指標

Dashboard 不另外保存統計數字，而是每次從 tickets 計算。避免 Ticket 已更新、指標卻忘記同步。AI 採用率公式為：

`resolved tickets with usedAiSuggestion = true / all resolved tickets × 100%`

## 10. Multi-Channel Architecture

未來每個來源有自己的 Adapter：Phone、Email、Web Form、Live Chat、Social、App Message。Adapter 只負責把外部格式轉成相同 `TicketInput`。正規化後，AI、Knowledge、Workspace 與儲存流程只處理一種資料結構，因此新增來源不需要重寫核心流程。

目前 Web Form 是真正可輸入的 UI；建立表單也可選其他五種 Channel，代表架構與資料模型已支援來源標記，但尚未連接外部平台 API。

Phone 未來流程：`Audio → Speech-to-Text → Transcript → Phone Adapter → Normalized Ticket → Common AI Pipeline`。

## 11. AI Boundary

AI 邏輯放在 `mockAiService.ts`，不寫在畫面元件中。現在可穩定 Demo 固定規則；未來可把函式內部換成後端 API，由後端呼叫 LLM。好處是 UI 不需知道使用哪家模型，也不會在前端暴露 API key。

## 12. Human-in-the-loop

AI Suggested Reply 永遠只是 draft。建立工單不會產生 Final Response；只有客服按下「核准並結案」後才保存。客服可先修改內容，系統也記錄是否修改。這降低幻覺、錯誤承諾、個資或語氣不當直接送給客戶的風險。

## 13. Error Handling

- 空白姓名、主旨或客戶訊息：表單顯示明確錯誤，不建立 Ticket。
- 找不到 selected ticket：App 回到目前列表畫面，不會崩潰。
- localStorage JSON 損壞或格式不符：載入初始 mock tickets。
- AI 函式例外：使用「請人工閱讀」摘要、Other、Medium 與基本回覆。
- Knowledge 函式例外或無結果：顯示沒有相符知識，允許人工處理。
- 空白最終回覆：核准按鈕停用。

## 14. Current Prototype vs Future Production

### Implemented now

- 專業 Dashboard、Ticket List、搜尋與狀態篩選。
- Tickets 使用三欄 Agent Workspace，將工單佇列、人工處理與 AI 輔助清楚分區。
- Ticket 建立、六種 Channel 選擇、必填驗證。
- Primary payment demo 的指定結果。
- deterministic mock AI 與 mock Knowledge Service。
- 可編輯回覆、人工修改偵測、核准結案、Final Response。
- localStorage persistence 與資料衍生 metrics。
- Customers、Knowledge Base、Analytics 導覽 placeholder。

### Future integration（尚未實作）

- 真正 Email、Live Chat、Social、App Webhook。
- Phone、Speech-to-Text、通話錄音處理。
- 真實 LLM、RAG、embeddings、vector database。
- 後端 API、多人共用資料庫、Authentication、SSO、RBAC。
- 真正對外寄送／回覆、稽核紀錄、監控與生產部署。

## 15. Instructor / Interview Questions

**這解決什麼商業問題？** 讓分散來源進入統一、可追蹤的客服流程，減少重複理解、分類、找 SOP 與寫回覆的工作。

**為什麼使用 Ticket？** Ticket 是每個客戶問題的標準工作單位，可保存來源、內容、狀態、AI 建議與最終決策。

**Channel 是什麼？Category 又是什麼？** Channel 是來源，例如 Email；Category 是問題類型，例如 Payment。

**為什麼要正規化？** 外部來源格式不同，正規化後核心流程只處理一種 TicketInput，降低耦合。

**Adapter 是什麼？** 是轉換層，把某平台資料轉為系統共同格式，不負責 AI 或客服流程。

**JSON 是什麼？** 是以鍵和值表示結構化資料的文字格式；localStorage 中用 JSON 保存 Ticket 陣列。

**API 是什麼？** 是軟體之間約定的溝通介面。正式版前端會透過 API 與後端及外部平台交換資料。

**Webhook 是什麼？** 是事件發生時由外部平台主動呼叫我方網址，例如收到新社群訊息時通知系統。

**為什麼分開 UI 與 AI Service？** 讓畫面不依賴特定模型，未來換供應商或 fallback 時不必重寫 UI。

**為什麼使用 LLM？** 未來 LLM 能理解比關鍵字更複雜的語意與上下文，改善摘要、分類與草稿品質；目前尚未連接。

**Knowledge Retrieval 是什麼？** 根據問題找出相關 FAQ 或 SOP，提供可依據的內容。目前依 Category 比對。

**為什麼不讓 AI 直接回答？** AI 可能誤解、幻覺或做出不當承諾，客服必須保有最後決定權。

**Priority 如何決定？** 目前以「非常急、無法、一直失敗」等關鍵字判為 High，其餘基準為 Medium；這是 mock 規則。

**資料存在哪裡？** 目前存在使用者瀏覽器的 localStorage，不會跨裝置或多人共享。

**AI 失敗怎麼辦？** 顯示人工閱讀 fallback，使用 Other／Medium，仍可讓客服處理和結案。

**為什麼現在用 localStorage？** 不需後端即可穩定展示完整流程與重新整理後保存，符合本階段範圍。

**以後可用什麼資料庫？** 可使用 PostgreSQL，並由後端 API 控制驗證、權限與交易。

**Phone 如何變成 Ticket？** 語音先經 Speech-to-Text 變成逐字稿，再由 Phone Adapter 正規化。

**Speech-to-Text 是什麼？** 把聲音訊號轉換成文字逐字稿的技術。

**真實 Email 整合需要什麼？** Email provider API、OAuth 授權、訊息同步、Email Adapter、重複事件處理與安全的伺服器端 token 儲存。

**如何部署？** 現在可部署 `dist/` 靜態網站；正式版會加 HTTPS API、資料庫、秘密管理、監控與身分驗證。
