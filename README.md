# Enterprise AI Ticket Copilot

企業客服工單智慧整合與 AI 回覆輔助系統。產品介面品牌為 **Relay — AI Ticket Copilot**。

本專案示範如何把客服訊息正規化為統一 Ticket，提供規則式 AI 分析、知識查詢與可編輯回覆草稿，再由客服人員確認 Final Response 並完成結案。

> **AI assists. Human decides.**
> AI 只提供分析與草稿；最終回覆與 Ticket 狀態必須由客服人員確認。

## Current Status

### IMPLEMENTED

- React + TypeScript + Vite 前端。
- FastAPI 後端 REST API。
- SQLModel 資料模型與 SQLite 持久化。
- Ticket 建立、讀取與更新。
- Knowledge 資料表與 Category-based 查詢。
- Ticket 與 Knowledge 的多對多關聯資料表。
- FastAPI 啟動時自動建立資料表。
- FastAPI 啟動時自動執行 idempotent Knowledge seeding；既有 Knowledge ID 會跳過，不會重複新增。
- Dashboard 與從 Ticket 資料衍生的指標。
- 三欄 Ticket Agent Workspace：工單佇列、人工工作區、AI Copilot。
- 六種 Channel 值、建立工單表單與必要欄位驗證。
- Deterministic mock AI：Summary、Category、Priority、Suggested Reply。
- 從後端 Knowledge database 依 Category 查詢相關內容。
- Ticket-Knowledge 關聯建立與重新載入。
- Suggested Reply 編輯、人工修改偵測、Human Review。
- Final Response、Resolved、`wasHumanEdited`、`usedAiSuggestion` 持久化到 SQLite。
- Customers、Knowledge Base、Analytics 導覽 placeholder。

### PLANNED / NOT IMPLEMENTED

- 真實 LLM provider 整合。
- 真實 RAG generation pipeline。
- Embedding、向量資料庫與 semantic retrieval。
- Gmail、電話、Live Chat、Social、App 等外部 Channel 整合。
- Speech-to-Text。
- 真正把 Final Response 發送至外部客戶平台。
- Authentication、SSO、RBAC、稽核紀錄。
- PostgreSQL、正式 migration 流程與 production deployment。
- Production-grade monitoring、secrets management 與 failure recovery。

## Current Architecture

```text
React UI
  → Channel normalization
  → deterministic mock AI analysis in browser
  → FastAPI Knowledge query
  → FastAPI Ticket API
  → SQLModel
  → SQLite
```

建立 Ticket 時，前端先執行規則式分析，再向後端查詢相同 Category 的 Knowledge，建立 Ticket，最後保存 Ticket-Knowledge 關聯。客服按下「確認並送出」後，前端透過 PATCH API 保存 Final Response 與 Resolved 狀態。

詳細架構與資料流見 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

## Technology Stack

### Frontend

- React
- TypeScript
- Vite
- lucide-react
- CSS
- ESLint

### Backend

- Python
- FastAPI
- SQLModel
- SQLAlchemy
- Pydantic
- SQLite
- Uvicorn

### Verification Support

- Playwright development dependency與現有瀏覽器回歸腳本

## Run Locally

目前前端 API URL 固定為 `http://127.0.0.1:8000`，因此本機需同時啟動 backend 與 frontend。

### 1. Start the backend

在第一個 PowerShell 視窗：

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

Backend 啟動時會：

1. 建立 `backend/relay.db` 與缺少的資料表。
2. 自動執行 Knowledge seed。
3. 依 Knowledge ID 跳過既有資料，因此可安全重複啟動。

健康檢查：`http://127.0.0.1:8000/health`

### 2. Start the frontend

在第二個 PowerShell 視窗、專案根目錄：

```powershell
npm install
npm run dev
```

開啟 Vite 顯示的本機網址，預設為 `http://127.0.0.1:5173` 或 `http://localhost:5173`。

### 3. Static checks

```powershell
npm run lint
npm run build
```

`npm run build` 只建立前端靜態檔；它不會打包或部署 FastAPI backend。

## Implemented API Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Backend health check |
| GET | `/tickets` | 讀取 Ticket 列表 |
| POST | `/tickets` | 建立 Ticket |
| PATCH | `/tickets/{ticket_id}` | 更新結案與 Final Response 欄位 |
| GET | `/knowledge?category=...` | 依 Category 查詢 Knowledge |
| POST | `/tickets/{ticket_id}/knowledge` | 建立 Ticket-Knowledge 關聯 |
| GET | `/tickets/{ticket_id}/knowledge` | 讀取 Ticket 已關聯 Knowledge |

## Demo

建議建立「王先生／付款一直失敗／Web Form」案例：

1. 前端產生 deterministic Payment / High 分析。
2. 後端 Knowledge database 回傳付款相關 SOP。
3. Ticket 與 Knowledge 關聯保存至 SQLite。
4. 客服編輯 AI draft。
5. 客服按「確認並送出」。
6. Final Response 與 Resolved 狀態保存至 SQLite。
7. 重新整理後由 backend 重新載入結果。

完整 3–5 分鐘腳本見 [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md)。

## Current Limitations

- AI 是前端固定關鍵字規則，不是真正 LLM。
- Knowledge retrieval 是 Category exact match，不是 RAG、embedding 或 semantic search。
- Ticket 建立與 Knowledge 關聯是兩個 API request，目前不是單一 transaction。
- API base URL 固定為本機位址。
- 「儲存草稿」與內部備註只存在目前 React 工作階段，尚未寫入 backend。
- 「重新生成」只重載既有 deterministic Suggested Reply。
- 「確認並送出」保存 Final Response，但不會實際聯絡客戶。
- 系統目前沒有 authentication 或 authorization。
- SQLite 適合本階段 prototype；目前沒有 production deployment 設定。

## Project Milestones

- **2026/10/08：個人專題規劃簡報**
- **2026/10/15：個人專題成果簡報**

## Documentation

- [技術解說](docs/TECH_EXPLAINER.md)
- [架構文件](docs/ARCHITECTURE.md)
- [Demo 腳本](docs/DEMO_SCRIPT.md)
