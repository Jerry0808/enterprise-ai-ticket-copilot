# 企業客服 AI 工單 Copilot — 歷史架構記錄

> **Historical / Superseded / Not current implementation（歷史／已被取代／非目前實作）**。
> 本文保留早期 MVP 快照，不可用於描述目前架構。現況請讀 [CURRENT_STATE](CURRENT_STATE.md)；工程入口為 [README](../README.md)。

本文件記錄早期階段的實作與當時規劃，保留供歷史參考。

## 1. Architecture Status

### IMPLEMENTED

- React + TypeScript + Vite frontend。
- FastAPI backend。
- SQLModel + SQLite persistence。
- Ticket create/read/update API。
- Knowledge database 與 Category filter API。
- Ticket-Knowledge association table 與關聯 API。
- Backend startup table creation。
- Automatic idempotent Knowledge seeding。
- Browser-side deterministic mock AI。
- Human Review、Final Response 與 Resolved persistence。

### PLANNED / NOT IMPLEMENTED

- Real LLM。
- RAG generation、embedding、vector database、semantic retrieval。
- External Email／Phone／Chat／Social／App integrations。
- Authentication、authorization 與 audit log。
- Production database、migration pipeline 與 production deployment。

## 2. System Diagram

```mermaid
flowchart LR
    subgraph Frontend[IMPLEMENTED — React Frontend]
      UI[Dashboard / Agent Workspace]
      AD[Channel normalization]
      AI[Deterministic mock AI]
      TS[Ticket API client]
      KS[Knowledge API client]
      HR[Human Review / Edit / Confirm]
    end

    subgraph Backend[IMPLEMENTED — FastAPI Backend]
      API[FastAPI REST API]
      BOOT[Startup bootstrap]
      ORM[SQLModel / SQLAlchemy]
      SEED[Idempotent Knowledge seed]
    end

    subgraph Storage[IMPLEMENTED — SQLite]
      T[(Ticket)]
      K[(KnowledgeEntry)]
      TK[(TicketKnowledge)]
    end

    subgraph Future[PLANNED — NOT IMPLEMENTED]
      CH[External Channel APIs]
      LLM[Real LLM]
      RAG[RAG / Embeddings / Vector DB]
      PROD[Production deployment]
    end

    UI --> AD --> AI
    AI --> KS --> API
    AI --> TS --> API
    HR --> TS
    API --> ORM
    BOOT --> ORM
    BOOT --> SEED --> K
    ORM --> T
    ORM --> K
    ORM --> TK
    TK --> T
    TK --> K

    CH -. planned .-> AD
    LLM -. planned .-> AI
    RAG -. planned .-> KS
    PROD -. planned .-> API
```

## 3. Runtime Components

### Frontend

`src/App.tsx` 是 application coordinator：

- 啟動時呼叫 backend 載入 Tickets。
- 由 Ticket 資料衍生 Dashboard metrics。
- 協調建立 Ticket、Knowledge linking 與 Ticket resolution。
- 保存目前 view、selected Ticket、search 與 filter state。

`src/components/TicketWorkspace.tsx` 負責：

- Ticket queue、搜尋與篩選。
- 原始客戶訊息。
- AI draft editor 與 Human Review。
- AI Analysis、相關 Knowledge 與 deterministic handling steps。
- 尚未持久化的 draft／internal note component state。

Frontend service boundaries：

- `channelAdapterService.ts`：把 UI input 正規化成共同 `TicketInput`。
- `mockAiService.ts`：在瀏覽器端執行 deterministic keyword rules。
- `knowledgeService.ts`：向 FastAPI 查詢 Knowledge。
- `ticketService.ts`：呼叫 Ticket 與 Ticket-Knowledge API，並轉換 snake_case backend model 與 camelCase frontend model。

### Backend

`backend/main.py` 提供 FastAPI application 與 REST endpoints。

`backend/models.py` 定義：

- `Ticket`
- `KnowledgeEntry`
- `TicketKnowledge`
- `TicketCreate`
- `TicketResolveRequest`
- `TicketPublic`
- `TicketKnowledgeLinkRequest`

`backend/database.py` 建立 SQLite engine、database session dependency 與資料表。

`backend/seed_knowledge.py` 定義固定 Knowledge seed。FastAPI lifespan 在建立資料表後自動執行 `seed_knowledge()`；每筆資料先依主鍵 ID 查詢，存在則 skip，不存在才 insert，因此是 idempotent bootstrap。

## 4. Persistence Model

```mermaid
erDiagram
    TICKET ||--o{ TICKET_KNOWLEDGE : links
    KNOWLEDGE_ENTRY ||--o{ TICKET_KNOWLEDGE : links

    TICKET {
      int id PK
      string customer_name
      string customer_email
      string subject
      string description
      string channel
      string category
      string priority
      string status
      string ai_summary
      string ai_suggested_reply
      string final_response
      bool was_human_edited
      bool used_ai_suggestion
      datetime created_at
    }

    KNOWLEDGE_ENTRY {
      string id PK
      string title
      string category
      string content
    }

    TICKET_KNOWLEDGE {
      int ticket_id PK,FK
      string knowledge_id PK,FK
    }
```

`TicketKnowledge` 使用 `(ticket_id, knowledge_id)` composite primary key，因此同一 Ticket-Knowledge pair 不會重複。

## 5. Startup Flow

1. Uvicorn 啟動 FastAPI。
2. FastAPI lifespan 呼叫 `create_db_and_tables()`。
3. SQLModel 對 `backend/relay.db` 建立缺少的資料表。
4. Lifespan 呼叫 `seed_knowledge()`。
5. Seed 逐筆依 Knowledge ID 查詢；既有資料 skip，新資料 insert。
6. API 開始接受 request。

自動 seed 只建立 Knowledge；目前沒有自動 Ticket seed。

## 6. Ticket Load Flow

1. React 啟動後呼叫 `GET /tickets`。
2. Frontend 把 backend numeric ID 轉為 `TK-0001` 顯示格式。
3. Frontend 對每個 Ticket 呼叫 `GET /tickets/{id}/knowledge`。
4. Ticket 與其相關 Knowledge 組合成 frontend `Ticket`。
5. Dashboard metrics 從目前 Ticket array 即時計算。

目前這是 `1 + N` request pattern；尚未實作 batch endpoint。

## 7. Ticket Creation Flow

1. 客服輸入 customer、subject、message 與 Channel。
2. `normalizeChannelInput()` 清理欄位。
3. Browser-side `analyzeTicket()` 產生 Summary、Category、Priority、Suggested Reply。
4. Frontend 呼叫 `GET /knowledge?category=...`。
5. Frontend 呼叫 `POST /tickets`，將 Ticket 與 mock AI output 寫入 SQLite。
6. Frontend 呼叫 `POST /tickets/{id}/knowledge` 保存 Knowledge links。
7. React state 加入新 Ticket，並切換到 Ticket Workspace。

Ticket creation 與 Knowledge linking 目前是兩個 request，不是單一 database transaction。

## 8. Human Review / Resolution Flow

1. 客服閱讀原始訊息與 AI draft。
2. 客服可編輯 Suggested Reply。
3. 客服按「確認回覆並結案」。
4. Frontend 呼叫 `POST /tickets/{id}/resolve`，只提交 `final_response`。
5. Backend 比較 Final Response 與 AI Suggested Reply，推導並保存：
   - `status = resolved`
   - `final_response`
   - `was_human_edited`
   - `used_ai_suggestion`
6. Reload 時由 backend 重新載入 Resolved Ticket。

「確認回覆並結案」目前不會呼叫任何外部 Email、Chat 或 Social API。

## 9. Implemented API

| Method | Endpoint | Behavior |
|---|---|---|
| GET | `/health` | 回傳 backend health |
| GET | `/tickets` | 回傳所有 Tickets |
| POST | `/tickets` | 建立 Ticket |
| POST | `/tickets/{ticket_id}/resolve` | 驗證 Final Response 並由 backend 完成結案狀態 |
| GET | `/knowledge` | 可用 Category exact match 篩選 Knowledge |
| POST | `/tickets/{ticket_id}/knowledge` | 驗證 Ticket／Knowledge 並建立缺少的 links |
| GET | `/tickets/{ticket_id}/knowledge` | 透過 join table 取得相關 Knowledge |

## 10. Current Boundaries and Limitations

- AI analysis 在 frontend 執行，並非 server-side LLM。
- Knowledge retrieval 是 Category exact match，不是 semantic retrieval。
- Frontend API base URL 固定為 `http://127.0.0.1:8000`。
- SQLite file 位於 `backend/relay.db`，並被 Git ignore。
- Backend 使用 `create_all()`，目前沒有 migrations。
- API 沒有 authentication 或 authorization。
- Draft 與 internal note 尚未 backend-persisted。
- Ticket 列表 API 目前沒有 explicit ordering 或 pagination。
- 尚未提供 production deployment configuration。

## 11. Planned Production Direction

以下皆為 **PLANNED，尚未實作**：

```text
External Channels
→ Channel-specific Adapters / Webhooks
→ Backend Ticket API
→ Real LLM with validated structured output
→ RAG / Embedding / Vector Search
→ Human Review
→ External Send API
→ Production Database / Audit / Monitoring
```

未來 Phone flow：

`Audio → Speech-to-Text → Transcript → Phone Adapter → Ticket API → Common AI Pipeline`
