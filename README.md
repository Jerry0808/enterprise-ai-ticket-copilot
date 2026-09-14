# Enterprise AI Ticket Copilot

企業客服工單智慧整合與 AI 回覆輔助系統。這是一個可操作、可解釋的 B2B 客服原型：把多來源訊息正規化為統一 Ticket，再提供 AI 分析、知識建議與回覆草稿，最後由客服人員核准。

## Current Scope

- Dashboard 與資料衍生指標
- Ticket List、搜尋、狀態篩選與既有 Ticket Workspace
- 建立 Ticket、選擇六種 Channel、必填驗證
- deterministic mock AI：摘要、Category、Priority、Suggested Reply
- mock Knowledge Service
- Suggested Reply 編輯、人工修改偵測、核准結案與 Final Response
- localStorage persistence
- Customers、Knowledge Base、Analytics placeholder

> Current prototype does NOT yet provide production integrations for all communication channels.

## Technology Stack

- React + TypeScript
- Vite
- localStorage
- lucide-react
- ESLint

## Run

需要 Node.js 18+。

```bash
npm install
npm run dev
```

瀏覽器開啟終端顯示的本機網址。Production build：

```bash
npm run build
npm run preview
```

程式碼檢查：

```bash
npm run lint
```

## Current Architecture

`Channel input → Channel Adapter → Normalized TicketInput → Mock AI → Mock Knowledge → Human Review → Resolved → Dashboard`

UI、Channel 正規化、AI、Knowledge 與 Ticket persistence 各有簡單且獨立的模組。詳細圖與邊界見 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

## Demo

建立「王先生／付款一直失敗／Web Form」案例，檢視 AI 與知識結果，修改回覆後核准結案。完整 3–5 分鐘腳本見 [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md)。

## Mock Limitations

- AI 是固定關鍵字規則，不是真正 LLM。
- Knowledge Retrieval 是 Category 比對，不是 RAG 或向量搜尋。
- localStorage 僅限單一瀏覽器，沒有多人同步、權限或伺服器備份。
- 選擇 Channel 只記錄來源；尚未連接 Gmail、聊天、社群、App 或電話平台。
- 系統不會真正把 Final Response 傳送給客戶。

## Roadmap

1. 建立後端 API 與 PostgreSQL，將 Ticket persistence 移出瀏覽器。
2. 由後端整合一個真實 LLM，保留目前 service contract 與 fallback。
3. 建立第一個 production Channel Adapter（建議 Email）。
4. 加入可引用來源的 Knowledge Retrieval / RAG。
5. 加入 SSO、RBAC、稽核紀錄與營運監控。

## Documentation

- [技術解說](docs/TECH_EXPLAINER.md)
- [架構文件](docs/ARCHITECTURE.md)
- [Demo 腳本](docs/DEMO_SCRIPT.md)
