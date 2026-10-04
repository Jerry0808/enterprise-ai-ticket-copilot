# 企業客服 AI 工單 Copilot

AI Customer Support Ticket Copilot

工單分析、知識檢索與回覆輔助系統

**AI assists. Human decides.（AI 協助，人類決定。）**

> 工作樹的階段現況與安全邊界見 [Current State（目前實作狀態）](docs/CURRENT_STATE.md)。
> 預設路徑仍為 Article-level RAG（文章層級檢索），尚未完成正式切換。`RAG_MODE=document` 明確啟用文件模式：7 份正式合成文件、12 個章節／切塊已在隔離 PostgreSQL + pgvector（資料庫與向量擴充）持久化並完成真實 Gemini 向量生成。文件模式不退回舊文章或 SQLite（測試資料庫）。最終生成品質验收仍待完成，不宣稱已凍結。狀態、實測與交接見 [文件 RAG 驗收紀錄](docs/DOCUMENT_RAG_V2_FINAL_ACCEPTANCE.md)及 [維護者技術指南](docs/OWNER_TECHNICAL_GUIDE.md)。

## 1. Project Overview（專案概述）

客服收到電子郵件或建立網站表單工單後，系統協助分析問題、查找知識與產生回覆草稿。
客服仍需閱讀原信、核對適用規則、編輯最終回覆並明確執行寄送。AI 不自主聯絡客戶。
這是可在本機驗證的工程 MVP（最小可行產品），不是已公開部署的企業客服平台。

## 2. Problem（問題）

人工處理需要閱讀分類、反覆搜尋 SOP（標準作業程序），回覆品質也受經驗影響。
AI 可減少部分搜尋與撰寫工作，但增加查證成本，並可能生成無依據政策或承諾。
客戶個資不應直接送往外部 AI，生成成功也不能視為答案正確或寄送核准。
本專案尚未以真人計時研究證明處理時間下降。

## 3. Core Workflow（核心流程）

```text
客戶工單 → 保存原始資料 → 本機個資遮罩 → AI 分析
→ 全域語意檢索 Top-3 → 保存／驗證知識關聯 → 有據 AI 草稿
→ 客服審核與修改 → 人工寄送 → SMTP 接受 → 結案
```

- 後端工作流程處理既有工單，重用 Python 業務服務，不以 HTTP 回呼自身端點。
- 新郵件先提交工單與收件映射，再進行 AI 補充；重複郵件不再次建單或跑 AI。
- 分析失敗時檢索可繼續；檢索／關聯失敗不產生假有據草稿。已保存進度保留，仍可人工處理。
- 電子郵件必須由 SMTP（郵件傳輸協定）成功接受後才結案；不等於保證客戶已收到。
- 網站表單結案只保存最終回覆與內部狀態，沒有外部網站回覆傳送整合。

## 4. Architecture（系統架構）

```text
瀏覽器 → React / TypeScript / Vite → FastAPI → SQLModel / SQLAlchemy
                                              ├─ PostgreSQL / SQLite
                                              ├─ 本機 Presidio → Gemini
                                              ├─ Gmail IMAP 收件
                                              └─ Gmail SMTP 寄件（人工操作）
```

前端只與 FastAPI 通訊，不持有資料庫、Gemini 或 Gmail 憑證。
`DATABASE_URL` 選擇持久化引擎；未設定時退回 `backend/relay.db`。SQLite 也用於隔離測試。
`create_all()` 建立缺少的表，啟動種子依知識 ID 新增／更新／保留正式 30 篇知識，無刪除重建。
生成模型由 `LLM_MODEL` 設定，程式預設 `gemini-3.6-flash`；向量模型固定如下節。

## 5. Key Features（主要功能）

- Gmail IMAP（郵件存取協定）唯讀收件、標準工單正規化與訊息 ID 冪等防重。
- 網站表單建單、真實資料儀表板與三區工作台：導覽、工單列表、主要工作區。
- Gemini 分析：分類、優先級、摘要；全域語意檢索與知識關聯保存。
- 文章層級知識來源、全文／條件預覽；草稿來源與知識來源分開呈現，沒有假逐句引用。
- 有據草稿、人工編輯、未送出編輯保護與「對題／有據／可寄」審核提示。
- 人工採用／修改 AI 或純人工回覆的來源紀錄；Gmail SMTP 寄送成功後結案。
- PostgreSQL 持久化與 SQLite 本機退回；本機個資保護、部分失敗處理。
- 安全中繼資料紀錄與階段延遲；展示種子工具及基本資安回歸測試。

通路列舉不等於外部整合：電話、即時聊天、社群與 App 訊息只有通路值，沒有相應連接器。

## 6. RAG Design & Evaluation（檢索增強生成設計與評估）

- Embedding（向量嵌入）：`gemini-embedding-001`，3072 維。
- Retrieval（檢索）：全域搜尋、餘弦相似度、Top-K = 3，不按分類硬篩。
- 正式知識 30 篇；固定 Gold Dataset（黃金資料集）20 案。
- 知識向量在程序記憶體快取；業務狀態存在關聯式資料庫，沒有向量資料庫。

專案負責人提供的既有固定資料集結果（本輪未重新呼叫 API）：

| 指標 | 結果 |
|---|---:|
| Hit@1（首位命中率） | 90% |
| Hit@3（前三位命中率） | 100% |
| MRR（平均倒數排名） | 0.9417 |
| Secondary Recall@3（次要知識召回率） | 90% |
| Precision@3（前三位精確率） | 48.33% |

分類式檢索容易遺漏跨分類知識，因此採用全域語意檢索。上述結果只支持本專案固定資料集的選擇，
不表示模型普遍優於其他模型。案例與計算工具在 `backend/evaluation/`；
完整原始執行報告尚未隨本輪整理保存，指標不是本輪重新量測。

## 7. Grounded Reply（有據回覆）

回覆只使用已保存並驗證的關聯知識。提示詞要求精簡、自然的繁體中文客服段落，
不得發明政策、金額、期限、結果或後續服務承諾。未來行動須有知識支持並滿足工單已證明的前置條件；
條件尚未成立就保留條件，不把「可以／若」改寫成「一定會」。資料與指令分開，生成結果仍須人工審核。

**Grounded Reply v1.1 — FROZEN（有據回覆 1.1——已凍結）**：依專案負責人本次確認，
EVAL-017、EVAL-002、EVAL-013 已成功生成並完成 Human Rubric Review（人工品質檢查）。
本輪未重跑；儲存庫舊評估文件仍記錄先前連線失敗，完整三案草稿／逐項驗收紀錄尚待歸檔。
這不是零幻覺或完美有據性的保證。

單案評估支援 `--case-id`；預設不連網，只有明確 `--real-call` 才生成。
評估使用記憶體 SQLite 與固定三篇知識，SDK 不自動重試，不寫入開發資料庫、不寄信或結案。

## 8. Privacy & AI Safety（隱私與 AI 安全）

原始資料保留於企業資料庫；Gemini 分析、工單查詢向量與草稿上下文先經本機 Presidio 遮罩。
使用無 NLP 模型引擎、模式辨識器與台灣自訂辨識器，不下載大型中文模型或呼叫外部個資 API。

- 支援電子郵件、常見台灣手機格式、通過檢查碼的台灣身分證與通過 Luhn 檢查的信用卡候選。
- 使用 `[EMAIL_1]`、`[PHONE_1]`、`[TW_ID_1]`、`[CREDIT_CARD_1]` 型別占位符。
- 映射只在後端記憶體，不傳到 Gemini 或前端，不寫入紀錄。
- Fail-closed（封閉失敗）：個資保護失敗不退回原文傳送外部 AI。
- Controlled rehydration（受控還原）：僅電子郵件／手機可還原，身分證／卡號保留占位符。

不涵蓋中文人名、地址或所有個資格式；模式辨識仍有漏判／誤判風險。邊界乾跑不是每次真實呼叫的稽核證明。

## 9. Security Audit v1（資安稽核第一版）

已完成 SQL 注入、XSS、秘密資訊、CORS 與 API 輸入驗證的靜態稽核及隔離回歸測試。
已修正空白主旨／描述，以及知識關聯請求忽略未知欄位。秘密保持後端環境變數；CORS 拒絕萬用來源。

這不是滲透測試、正式環境安全認證、完整 OWASP Top 10 合規或企業級安全。
**未實作身分驗證與權限控制，不應將目前 API 公開給不受信任的使用者。**
詳細範圍見 [SECURITY_AUDIT.md](backend/SECURITY_AUDIT.md)。

## 10. Testing（測試）

先前 MVP 資安稽核的隔離回歸快照：後端 **142 / 142**、前端呈現／安全測試 **20 / 20**。
這是歷史驗證數字，不代表後續可靠性強化與 Document RAG 離線階段的最新測試總數。
`npm run lint`、`npm run build`、`pip check`、`git diff --check` 均通過。
測試使用暫時 SQLite、模擬 Gemini／郵件，不宣稱為真實 PostgreSQL 或真實收寄件測試。

專案根目錄：

```powershell
node --test tests/frontend/presentation.test.mjs
npm run lint
npm run build
git diff --check
```

在 `backend`：

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe manual_verify_gemini_boundary.py
```

最後一條是預設無外部請求的個資邊界乾跑。不要以整個 backend 目錄做測試探索：
歷史 `test_gemini.py` 在執行／匯入時會發出真實呼叫。

## 11. Demo Dataset（展示資料集）

展示種子工具目標是獨立 `ticket_copilot_demo`：正式 30 篇知識與 5 張合成工單，
涵蓋重複扣款、退款未入帳、帳號安全、配送延遲與資訊不足。所有客戶使用 `example.com`。

工具完成且隔離冪等測試通過；**本輪未連資料庫驗證展示 DB 實際存在或筆數**。
先前建立展示 DB 曾遇到應用帳號無建立資料庫權限；須由管理員建立及配置權限後執行。
工具強制明確 `DEMO_DATABASE_URL`、本機 PostgreSQL 與含 demo 的資料庫名，不退回開發連線。
不刪除開發資料，不更名／搬移 `relay.db`。

種子不偽造分析、草稿、知識關聯、寄件或結案。Email 通路種子沒有收件身分，不能直接當可寄送郵件。
真正收寄展示須另以合成測試 Gmail 收件，走 AI、人工審核及 SMTP 接受後結案。
操作見 [DEMO_DATASET.md](backend/DEMO_DATASET.md)。

## 12. Known Limitations（已知限制）

- **未實作**：身分驗證、RBAC（角色權限）、速率限制、完整稽核軌跡、SLA（服務時限）、正式升級系統、多租戶。
- Gmail 使用單一測試帳號／App Password（應用程式密碼）；沒有附件、CC/BCC、退信或送達回執。
- 沒有持久背景工作佇列；外部服務配額、網路與逾時會影響同步工作流程。
- 沒有向量資料庫、混合搜尋、重排序或逐句引用；知識來源只追溯至文章。
- SMTP 接受不等於送達；SMTP 與 DB 無法提供真正 exactly-once（恰好一次）交付，保存不確定時不可盲目重寄。
- 多階段有多次提交，並非跨外部服務的原子交易；已保存進度可能部分完成。
- 人工未送出修改主要保留於前端工作階段，沒有永久草稿保存 API。
- `create_all()` 不會更新既有表欄位，不是完整資料表遷移管理。
- 尚無正式部署／完整安全強化；本機通過不等於雲端正式環境就緒。

## 13. Local Development（本機執行）

需要 Node.js/npm、Python（既有環境為 3.12），及選用的本機 PostgreSQL。
從專案根目錄建立後端環境（已存在 `.venv` 時跳過建立）：

```powershell
Set-Location backend
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

啟動前依範例手動準備私有環境設定，**不要覆寫既有 `.env`**。
後端 `.env` 已被忽略；正式秘密不得提交。

| 設定 | 用途 |
|---|---|
| `GEMINI_API_KEY` | 後端 Gemini 憑證 |
| `LLM_MODEL` | 生成模型，程式預設 `gemini-3.6-flash` |
| `DATABASE_URL` | PostgreSQL 連線；未設定時使用本機 SQLite |
| `CORS_ORIGINS` | 明確允許的前端來源，逗號分隔 |
| `EMAIL_IMAP_*` | Gmail 唯讀收件設定 |
| `EMAIL_SMTP_*` | Gmail SMTP 設定；省略帳號／密碼時重用收件設定 |
| `DEMO_DATABASE_URL` | 只供展示種子工具使用 |
| `VITE_API_BASE_URL` | 前端公開 API 網址；不可包含秘密 |

環境範例見 [backend/.env.example](backend/.env.example) 與 [.env.example](.env.example)。
目前 SDK 用戶端在模組載入時建立，啟動後端前須配置 Gemini 憑證；不宣稱可在完全沒有金鑰時啟動。
郵件操作另需 Gmail 設定，不能用假成功代替。啟動會建立缺少的表並執行知識種子，請確認目標 DB。

另一個視窗在專案根目錄：

```powershell
npm install
npm run dev
```

本機 API 預設 `http://127.0.0.1:8000`；健康檢查為 `/health`（程序存活，非資料庫就緒檢查）。
前端開發模式有本機退回值；正式執行必須提供 `VITE_API_BASE_URL`。前端建置不會部署 FastAPI。

## 14. Project Status（專案狀態）

| 狀態 | 範圍 |
|---|---|
| Completed（已完成） | 核心工單／AI／知識／人工審核／郵件服務、個資防護、前端環境設定、基本紀錄、資安回歸與展示種子工具 |
| Completed（負責人確認） | 有據回覆 1.1 三案真實生成與人工驗收；本輪不重跑 |
| Partial（部分完成） | 展示 DB 實際建立／畫面確認、評估原始證據歸檔、秘密歷史檢查與正式部署準備 |
| Future Work（未來工作） | 已知限制所列能力；非目前產品功能，不承諾本次展示前實作 |

規劃簡報：2026/10/08；成果展示：2026/10/15。
舊架構、技術解說與展示腳本保留歷史階段內容，不得拿其中模擬 AI／分類檢索等描述當目前架構；
本 README 為目前工程入口。
