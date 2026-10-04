# 企業客服 AI 工單 Copilot — 歷史技術解說

> **Historical / Superseded / Not current implementation（歷史／已被取代／非目前實作）**。
> 本文不是目前技術說明。現況請讀 [CURRENT_STATE](CURRENT_STATE.md)；工程入口為 [README](../README.md)。

以下內容以當時歷史階段的 source code 為準；其中 **PLANNED / NOT IMPLEMENTED** 是當時狀態，不是目前狀態。

## 1. Product Overview

企業客服 AI 工單 Copilot 在此歷史階段讓客服人員建立與讀取 Ticket，查看規則式 AI 分析、查詢 Knowledge database、編輯 Suggested Reply，最後由人員確認 Final Response 並將 Ticket 標示為 Resolved。

核心原則：

> **AI assists. Human decides.**

AI 不會自動聯絡客戶，也不會自行完成最終結案決策。

## 2. Business Problem

企業客服問題分散在 Email、電話、網站表單、Live Chat、社群與 App。客服通常需要重複完成：

1. 閱讀原始訊息。
2. 建立 Ticket。
3. 分類與判斷急迫性。
4. 查找 SOP／FAQ。
5. 撰寫回覆。
6. 人工確認並記錄結果。

本專案以統一 Ticket 串起這些步驟，建立可逐步擴充的產品 foundation。

## 3. End-to-End Flow

目前已實作：

```text
Web Form / selected Channel
→ Normalized TicketInput
→ deterministic mock AI in browser
→ FastAPI Knowledge query
→ Ticket + Ticket-Knowledge persistence
→ Editable Suggested Reply
→ Human Review
→ Final Response + Resolved in SQLite
```

重新整理頁面後，React 會從 FastAPI 重新載入 Ticket 與其 Knowledge relationships。

## 4. Architecture

```mermaid
flowchart TD
  FORM[Create Ticket UI] --> AD[Channel Adapter]
  AD --> INPUT[TicketInput]
  INPUT --> AI[Deterministic Mock AI]
  AI --> KAPI[Knowledge API Client]
  AI --> TAPI[Ticket API Client]

  KAPI --> FASTAPI[FastAPI]
  TAPI --> FASTAPI
  FASTAPI --> ORM[SQLModel / SQLAlchemy]
  ORM --> DB[(SQLite)]

  DB --> T[Ticket]
  DB --> K[KnowledgeEntry]
  DB --> TK[TicketKnowledge]

  TAPI --> WORKSPACE[Agent Workspace]
  WORKSPACE --> HUMAN{Human confirms?}
  HUMAN -- no --> WORKSPACE
  HUMAN -- yes --> RESOLVE[POST Final Response to Resolve action]
  RESOLVE --> FASTAPI
```

### Frontend responsibilities

- 顯示 Dashboard、Ticket Queue 與 Agent Workspace。
- 管理 view、selection、search、filter、draft 等 UI state。
- 正規化 Channel input。
- 執行 deterministic mock AI。
- 呼叫 FastAPI Ticket 與 Knowledge endpoints。
- 把 backend snake_case model 轉為 frontend camelCase model。

### Backend responsibilities

- 建立與管理 SQLite connection。
- 建立資料表。
- 自動 seed Knowledge。
- 提供 Ticket create/read/update。
- 提供 Knowledge Category query。
- 保存並查詢 Ticket-Knowledge relationships。
- 保存 Final Response 與 Human Review flags。

## 5. Technology Map

| Technology | What it is | Why it exists | Without it |
|---|---|---|---|
| React | Component-based frontend library | 管理互動式工作台與 state-driven rendering | 需要手動同步 DOM 與狀態 |
| TypeScript | Typed JavaScript | 定義 Ticket、Knowledge、Channel 等 frontend contracts | 欄位錯誤較晚才被發現 |
| Vite | Frontend dev/build tool | 啟動開發伺服器並建立前端 production assets | 需要自行配置打包流程 |
| FastAPI | Python API framework | 提供 REST endpoints、validation 與 OpenAPI | Frontend 無集中式 persistence API |
| Pydantic / SQLModel | Validation + ORM models | 以 Python model 連接 API contract 與 database tables | API 與資料庫欄位需手動轉換 |
| SQLAlchemy | Database engine layer | SQLModel 底層 database 操作 | 需自行管理 SQL connection 與 mapping |
| SQLite | File-based relational database | 不需外部 DB server 即可持久化 prototype | Ticket reload 後無可靠 server-side資料來源 |
| Uvicorn | ASGI server | 執行 FastAPI application | Backend 無 HTTP runtime |
| lucide-react | Icon component library | 提供一致 UI icons | 導覽與動作辨識度下降 |
| ESLint | Static analysis | 檢查 frontend 常見錯誤與規則 | 需完全依賴人工 review |

CSS 為專案自寫；目前沒有大型 UI framework。

## 6. File Map

### Frontend

| File | Responsibility |
|---|---|
| `src/App.tsx` | Application state、navigation、Ticket create／load／resolve orchestration、Dashboard metrics |
| `src/components/CreateTicketModal.tsx` | Ticket intake form、validation、primary demo input |
| `src/components/TicketWorkspace.tsx` | Queue、customer message、draft editor、Human Review、AI Copilot |
| `src/types/ticket.ts` | Frontend Ticket／Knowledge types 與固定 business values |
| `src/services/channelAdapterService.ts` | 正規化 Channel input |
| `src/services/mockAiService.ts` | Deterministic keyword analysis boundary |
| `src/services/knowledgeService.ts` | 呼叫 backend Knowledge API |
| `src/services/ticketService.ts` | Ticket API、Knowledge-link API、backend/frontend model conversion |
| `src/styles.css` | Dashboard、Workspace、Modal、responsive styles |

### Backend

| File | Responsibility |
|---|---|
| `backend/main.py` | FastAPI app、lifespan、CORS、REST endpoints |
| `backend/database.py` | SQLite URL、engine、table creation、session dependency |
| `backend/models.py` | SQLModel database tables 與 request／response models |
| `backend/seed_knowledge.py` | Seed content 與 idempotent seed function |
| `backend/check_db.py` | 開發用 Knowledge database inspection helper |
| `backend/check_ticket_knowledge.py` | 開發用 Ticket-Knowledge inspection helper |
| `backend/requirements.txt` | Python dependency versions |

## 7. Core Data Model

### Frontend Ticket

Frontend 使用 camelCase：

- `id`
- `customerName`, `customerEmail`
- `subject`, `message`, `channel`, `createdAt`
- `category`, `priority`, `status`
- `aiSummary`, `aiSuggestedReply`
- `relevantKnowledge`
- `finalResponse`
- `wasHumanEdited`, `usedAiSuggestion`

### Backend Ticket

Backend 與 SQLite 使用 snake_case：

- `id`：integer primary key
- `customer_name`, `customer_email`
- `subject`, `description`, `channel`
- `category`, `priority`, `status`
- `ai_summary`, `ai_suggested_reply`
- `final_response`
- `was_human_edited`, `used_ai_suggestion`
- `created_at`

### KnowledgeEntry

- `id`：string primary key，例如 `KB-PAY-001`
- `title`
- `category`
- `content`

### TicketKnowledge

- `ticket_id`：foreign key + composite primary key
- `knowledge_id`：foreign key + composite primary key

這個 join table 讓一個 Ticket 可以連結多筆 Knowledge，也讓同一筆 Knowledge 可被多個 Tickets 使用。

## 8. Core Functions and Endpoints

### `normalizeChannelInput(channel, input)`

- Input：UI fields 與 Channel。
- Processing：trim 文字並補合理 fallback。
- Output：統一 `TicketInput`。
- Purpose：隔離外部來源格式與共同 Ticket flow。

### `analyzeTicket(ticket)`

- Input：`TicketInput`。
- Processing：以 subject + message keyword 判斷 Category 與 Priority。
- Output：Summary、Category、Priority、Suggested Reply。
- Purpose：建立未來可替換的 AI boundary。
- Current reality：deterministic mock，不是真正 LLM。

### `fetchKnowledge(category)`

- Input：Category。
- Processing：呼叫 `GET /knowledge?category=...`。
- Output：SQLite 中相同 Category 的 Knowledge entries。
- Current reality：exact Category match，不是 semantic retrieval。

### `loadTickets()`

- 呼叫 `GET /tickets`。
- 將 backend Ticket 轉成 frontend Ticket。
- 對每個 Ticket 呼叫 `GET /tickets/{id}/knowledge`。
- 回傳包含 relationships 的 Ticket array。

### `seed_knowledge()`

- FastAPI startup 自動呼叫。
- 對每個 seed item 依 ID 查詢。
- Existing ID：skip。
- Missing ID：insert。
- 最後 commit 一次。
- 結果：可安全重複執行，不會建立相同 ID 的重複資料。

### Implemented API

| Endpoint | Input | Output / Effect |
|---|---|---|
| `GET /health` | none | Backend status |
| `GET /tickets` | none | `TicketPublic[]` |
| `POST /tickets` | `TicketCreate` | 建立並回傳 Ticket |
| `POST /tickets/{id}/resolve` | `TicketResolveRequest` | 驗證 Final Response 並由 backend 推導結案狀態 |
| `GET /knowledge` | optional Category query | `KnowledgeEntry[]` |
| `POST /tickets/{id}/knowledge` | Knowledge IDs | 建立缺少的 relationships |
| `GET /tickets/{id}/knowledge` | Ticket ID | 已關聯 Knowledge entries |

## 9. Important Code Walkthrough

### Backend bootstrap

FastAPI lifespan 先呼叫 `create_db_and_tables()`，再呼叫 `seed_knowledge()`。順序很重要：Knowledge table 必須先存在，seed 才能查詢或新增資料。

### Create Ticket orchestration

`App.tsx` 目前依序：

1. normalize input；
2. run mock AI；
3. fetch Knowledge；
4. POST Ticket；
5. POST Ticket-Knowledge links；
6. update React state。

這已建立清楚 service boundaries，但 Ticket create 與 Knowledge linking 尚未包在單一 backend transaction。

### Backend/frontend model mapping

Backend 使用 numeric ID 與 snake_case；frontend 顯示 `TK-0001` 並使用 camelCase。`ticketService.ts` 集中處理這個 mapping，UI 不需要知道 database naming conventions。

### Human edit detection

送出前比較：

`finalResponse.trim() !== aiSuggestedReply.trim()`

結果寫入 `was_human_edited`。同時把 `used_ai_suggestion` 設為 true，供 Dashboard AI Adoption metric 使用。

## 10. Multi-Channel Architecture

### IMPLEMENTED

- Ticket model 支援 Phone、Email、Web Form、Live Chat、Social、App Message 值。
- Create Ticket UI 可選擇以上 Channel。
- `normalizeChannelInput()` 建立共同 `TicketInput`。

### PLANNED / NOT IMPLEMENTED

- Gmail／Microsoft Email API。
- Telephony platform。
- Live Chat provider integration。
- Social media webhook。
- App messaging webhook。

未來 Phone flow：

`Audio → Speech-to-Text → Transcript → Phone Adapter → Ticket API → Common AI Pipeline`

目前 Audio、Speech-to-Text 與 Phone Adapter 都尚未實作。

## 11. AI Boundary

AI 邏輯位於 `mockAiService.ts`，不在 UI component 內。這個分離讓未來可以改成 backend LLM API，而不必重寫 Ticket Workspace。

目前狀態：

- Keyword rules：IMPLEMENTED。
- Real LLM：NOT IMPLEMENTED。
- Validated model structured output：NOT IMPLEMENTED。
- Prompt management：NOT IMPLEMENTED。
- Provider timeout／rate-limit handling：NOT IMPLEMENTED。

## 12. Knowledge Retrieval Boundary

目前 Knowledge 是真正保存於 SQLite 的 database records，也能與 Tickets 建立 persisted relationships。

但是 retrieval algorithm 只是：

```text
KnowledgeEntry.category == requested category
```

因此必須正確描述為 **database-backed Category retrieval**，不能描述為 real RAG 或 semantic search。

以下皆未實作：

- Embeddings。
- Vector database。
- Semantic similarity。
- Chunking。
- Reranking。
- LLM answer generation grounded by retrieved documents。

## 13. Human-in-the-loop

Suggested Reply 永遠只是 draft。只有客服按「確認回覆並結案」後，frontend 才呼叫 Resolve API，並只提交 Final Response。Backend 會推導並保存：

- Final Response。
- Resolved status。
- Human edit flag。
- AI suggestion usage flag。

這是產品最重要的 trust boundary。Prototype 不會把內容真正送到外部 Channel。

## 14. Error Handling — Current Reality

### IMPLEMENTED

- Create form 阻止空白 customer name、subject、message。
- FastAPI 對不存在的 Ticket／Knowledge 回傳 404。
- Frontend API functions 對非 2xx response 拋出 Error。
- 載入單一 Ticket Knowledge 失敗時，保留 Ticket 並記錄 console error。
- Knowledge query 失敗時，建立流程可使用空 Knowledge array 繼續到下一步。
- 空白 reply 時，確認按鈕停用。

### NOT IMPLEMENTED

- 完整 user-facing API error UI。
- Retry／timeout／cancellation strategy。
- Idempotent Ticket creation request。
- Ticket create + Knowledge linking transaction。
- Global observability 與 structured logging。

## 15. IMPLEMENTED vs PLANNED

### IMPLEMENTED NOW

- React frontend。
- FastAPI backend。
- SQLModel + SQLite persistence。
- Ticket create/read/update。
- Knowledge database。
- Ticket-Knowledge persisted relationships。
- Automatic idempotent Knowledge seeding。
- Browser-side deterministic mock AI。
- Category-based Knowledge retrieval。
- Editable Suggested Reply。
- Human Review。
- Final Response and Resolved persistence。
- Data-derived Dashboard metrics。

### PLANNED / NOT IMPLEMENTED

- Real LLM。
- Real RAG generation。
- Embedding semantic retrieval。
- Vector database／reranking。
- Real external Channel integrations。
- Real outbound customer messaging。
- Authentication／SSO／RBAC。
- PostgreSQL／schema migrations。
- Production deployment、monitoring、secrets management。

## 16. Instructor / Interview Questions

**目前資料存在哪裡？**

Ticket、Knowledge 與 Ticket-Knowledge relationships 存在 `backend/relay.db` SQLite database。

**localStorage 還是主要 persistence 嗎？**

不是。現在主要 persistence 是 FastAPI + SQLModel + SQLite。Draft 與 internal note 仍只在目前 React 工作階段中。

**Knowledge 會自動建立嗎？**

會。FastAPI startup 在建表後呼叫 idempotent `seed_knowledge()`。既有 ID 會 skip。

**目前是真正 AI 嗎？**

不是。現在是 deterministic keyword rules，用來驗證 workflow 與 AI service boundary。

**目前是 RAG 嗎？**

不是。Knowledge 存在 database，但 retrieval 是 Category exact match，沒有 embeddings、vector search 或 LLM grounded generation。

**為什麼需要 TicketKnowledge table？**

它保存 Ticket 與 Knowledge 的關聯，讓重新整理後仍知道某 Ticket 使用哪些 Knowledge entries。

**為什麼不用 AI 自動送出？**

模型可能誤解或產生不當承諾。Human Review 確保責任與最終決策仍由客服人員掌握。

**重新整理後什麼會保留？**

Backend 已保存的 Ticket、Knowledge links、Final Response 與 Resolved 狀態會保留。尚未確認送出的 local draft 與 internal note 不會保留。

**如何啟動系統？**

分別啟動 Uvicorn FastAPI backend 與 Vite frontend。Frontend 目前固定呼叫 `127.0.0.1:8000`。

**目前可以 production deployment 嗎？**

尚未完成。缺少 production database、migration、authentication、environment configuration、deployment manifest、monitoring 與 secrets management。

## 17. Project Milestones

- **2026/10/08：個人專題規劃簡報**
- **2026/10/15：個人專題成果簡報**
