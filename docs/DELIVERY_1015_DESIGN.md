# 10/15 品質管理增量設計

日期：2026-10-08。此文件描述程式與待驗收邊界，不是 production-ready 聲明。

## 現況盤點

- React/TypeScript/Vite；`src/App.tsx` 保存工單後另外觸發 AI workflow。
- FastAPI `backend/main.py`：POST /tickets 先 commit；POST /tickets/{id}/ai-workflow 執行 RAG／草稿。
- Document 模式摘要分析預設跳過。Legacy 保留明確 rollback，沒有 silent fallback。
- PostgreSQL `vector(3072)`、exact cosine `<=>`；Top-5、每份文件最多兩段；未新增索引、門檻或 reranking。
- `DocumentRagDraft` 保存不可變原始草稿、customer reply、生成模型、Prompt 版本及 RetrievalRun。
- 前端解析引用，只顯示 cited sources。有效標籤不等於主張正確。
- 正式 Gemini 草稿流程保持不變；Step 5-2 provider 模組與 19 項測試保留，但未接線。
- 文件位於 `backend/knowledge_corpus/novashop/`，前端現有 catalog/PDF 透過 Vite 資產打包。檢索讀 DB 內容，不讀開發機絕對路徑。
- 原先沒有正式帳號/RBAC；本增量只新增 cloud_demo 共用帳密保護，不是企業角色平台。
- 尚無既有 schema migration framework；本次提供明確執行的 additive migration，不導入新框架。
- 開始時已有多個未提交檔案及 artifacts／簡報輸出；均保留，不執行 commit/push。

## 原本架構

```text
React → POST /tickets → Ticket commit
      → POST /tickets/{id}/ai-workflow
          → PII guard → Gemini query embedding → pgvector
          → RetrievalRun + evidence commit
          → Gemini draft → citation validation → DocumentRagDraft commit
      → read sources / human edits → human send or internal resolve
```

## 目標增量架構

```text
                         PostgreSQL
Ticket → RAG → original draft ──→ pending quality task
                   │                 │
                   │          bounded DB claim (commit)
                   │                 ↓
                   │        privacy-prepared evidence
                   │                 ↓
                   │          Azure structured review
                   │                 ↓
                   │        validate / persist result
                   ↓                 ↓
           editable workspace ← read-only quality API → supervisor page
                   ↓
        HUMAN simulated send → demo receipt + resolved (single transaction)
```

## 核心模組與 WHY

| 模組 | 為何存在 |
|---|---|
| `quality_evaluation_service.py` | 跨產業四維度契約、安全外送、結構及引用驗證；不推論企業新規則 |
| `quality_task_service.py` | 待辦要能跨重啟保存；claim 要在模型呼叫前 commit，並限制執行次數 |
| `quality_models.py` | 評估不能塞進草稿文字；保留草稿/來源版本、結果及失敗狀態 |
| `quality_api.py` | 客服與主管讀同一 DB 事實；模擬發送明確與 SMTP 分開 |
| `demo_access_service.py` | 公開 Demo 不允許匿名取得工單，也不能繞過展示限制呼叫真實郵件 |
| `QualityPanel.tsx` | 呈現風險、不確定與失敗，不攔住人工編輯、不認證人工修改 |
| `QualityPage.tsx` | 樣本數、分母及規則版本透明，個案使用自己的原始草稿/來源 |

## 資料庫增量

三張新表使用獨立 metadata；既有 Ticket/RAG 表不 alter、不刪除。

- `quality_evaluation`：Ticket→N 評估、Draft→每個 rule_version 至多一筆；直接 FK 到 draft/run。
- `demo_submission`：每張 Ticket 至多一筆人工模擬發送收據，不寫入 EmailOutboundDelivery。
- `ai_daily_budget`：UTC 日期＋呼叫種類的原子預留計數，包括失敗或結果不明，**不是實際帳單**。

Migration：`backend/migrate_quality.py --apply`，要求已存在 Document PostgreSQL DB。只新增表、索引與限制，不遷移資料。邏輯回復：關閉品質與 Demo flag，保留新增資料；實體 drop 不自動提供／執行。需要物理回復時先備份，再另行批准。

## API

| API | 行為 |
|---|---|
| GET /quality/tickets/{id} | 目前最新原始草稿、指定規則的評估；不生成 |
| GET /quality/summary | 所有保存草稿的統計、目前規則版本結果、最近100筆個案 |
| GET /quality/evaluations/{id} | 指定評估的原始草稿、該次 run 來源及目前最終回覆 |
| POST /quality/evaluations/{id}/retry | 僅明確拒絕／設定失敗可人工重試，總嘗試最多2次；timeout/unknown 禁止 |
| GET /demo/config | Demo/品質設定，不回秘密 |
| POST /tickets/{id}/demo-send | 人工動作；保存回覆、模擬收據並結案，不呼叫郵件 |

## 交易與恢復

1. Ticket 先獨立保存，不受 AI 失敗影響。
2. Draft 保存交易內，使用 savepoint 建立唯一 pending 評估；enqueue 失敗只記安全錯誤，不回滾草稿。
3. 評估 claim、attempt 與 daily reservation 先 commit，模型呼叫不佔 DB transaction。
4. 完成時只更新仍持有 claim_token 的 running 任務；不寫 Ticket/草稿內容。
5. 重啟後 pending 可繼續；超過5分鐘 running 標記 `interrupted_outcome_unknown`，不自動重送模型。
6. 明確可重試錯誤需要人工 POST，最多兩次；SDK max_retries=0，沒有 fallback。

限制：這是應用內單一 thread＋DB 待辦，不是 durable queue 服務。主機休眠時不執行，喚醒後繼續。若 enqueue 本身失敗，草稿保留但可能沒有任務；主管「未評估」會呈現，沒有默默回補歷史資料或自動產生成本。突發中斷仍可能已計費而未保存結果，故不宣稱 exactly-once billing。

## 不變條件

- AI 評估不發信、不結案、不覆寫原始草稿、不修改人工編輯。
- 客服看見的結果只屬於目前 draft ID；主管可回看舊 draft，不用最新來源代替。
- 不確定不算 pass/fail；重大風險獨立顯示。
- 模擬寄送不冒充 SMTP accepted 或實際送達。原 live 流程保留，但 Demo mode 入口阻擋。

## 部署架構與風險

Vercel 靜態前端 → HTTPS Render FastAPI（1 worker）→ Supabase PostgreSQL/TLS；模型 key 僅後端。部署設定已準備，不代表服務已建立。實際部署、DB copy、真人登入與付費驗收必須另行批准。

風險：免費休眠、512MB 主機相依套件記憶體、外部模型拒答/503、Supabase Data API 權限、人工共享密碼不是 RBAC、評估模型誤判／提示注入。這些均需正式外部驗收，不用 Mock 掩蓋。
