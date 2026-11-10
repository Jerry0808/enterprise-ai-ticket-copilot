# 10/15 部署與啟用手冊

2026-10-08。部署設定已準備；尚未公開部署、搬遷資料或完成雲端實測。

## 最短決策

先保留既有本機備援。新功能先以關閉旗標交付，完成新增表與受控驗收才啟用。不要把開啟前端選單當成後端已完成設定。

| 位置 | 設定名稱 | 用途／安全預設 |
|---|---|---|
| Backend | DATABASE_URL | PostgreSQL psycopg URL；雲端必須 sslmode=require 或更嚴格；只放後端秘密管理 |
| Backend | RAG_MODE | document，明確指定；不改原預設 |
| Backend | QUALITY_EVALUATION_ENABLED | 預設 false；true 會處理保存的 pending 任務，可能呼叫付費 Azure |
| Backend | AZURE_OPENAI_ENDPOINT / AZURE_OPENAI_API_KEY / AZURE_OPENAI_DEPLOYMENT | 評估器部署；不能放到 VITE_* |
| Backend | GOOGLE_API_KEY / LLM_MODEL | 原本 Gemini 草稿／Embedding 設定 |
| Backend | EMAIL_MODE | demo：阻擋 SMTP／IMAP API，啟用人工模擬發送；原本 live 保留 |
| Backend | APP_ENV | cloud_demo 啟動共用存取保護；local 不代表公開安全 |
| Backend | DEMO_ACCESS_USERNAME / DEMO_ACCESS_PASSWORD | 私下提供的展示帳密；密碼至少16字元；不是 RBAC |
| Backend | CORS_ORIGINS | 明確 HTTPS 前端 origin，以逗號分隔，無路徑、無 * |
| Backend | DEMO_ALLOW_AI | cloud_demo 預設 false；true 才允許生成／評估，需先確認費用授權 |
| Backend | AI_GENERATION_DAILY_LIMIT / AI_EVALUATION_DAILY_LIMIT | UTC 日請求預留上限，建議10／20；失敗也計入，不是 Token 或金額上限 |
| Frontend build | VITE_API_BASE_URL | 後端 HTTPS URL；本機為 http://127.0.0.1:8000 |
| Frontend build | VITE_QUALITY_ENABLED | true 顯示評估與主管品質頁 |
| Frontend build | VITE_EMAIL_MODE | demo 顯示模擬發送；必須與後端一致 |
| Frontend build | VITE_DEMO_AUTH | 雲端 true；只保存在記憶體的帳密，重新整理需再登入 |

## 本機啟用新功能（需安全輸入連線設定）

既有 start-demo.ps1 仍是原本 Interactive／Replay 備援，不自動新增品質資料表、不自動啟用模型評估。Replay 保持唯讀。

1. 開 Docker Desktop，啟動**既有** ticket-copilot-rag-phase5。不存在就停止，不重建。
2. 在安全的本機終端機設定 DATABASE_URL；沿用既有 Read-Host -AsSecureString 密碼流程。不貼密碼／連線字串到對話、不寫入 repo。
3. 到 backend 執行下列唯讀檢查：

   ```powershell
   .\.venv\Scripts\python.exe cloud_readiness.py
   ```

   預期 ready=true，文件7、active7、chunks12、embeddings12、維度3072；不呼叫任何 AI。
4. 先備份並確認復原方式，再明確執行 additive migration：

   ```powershell
   .\.venv\Scripts\python.exe migrate_quality.py --apply
   ```

   只新增 quality_evaluation、demo_submission、ai_daily_budget；不 alter 原表，不搬資料。**本機本次已在備份後套用相同ORM產生的冪等DDL；雲端尚未套用。**不提供自動 drop，停用功能時保留資料。
5. 先以 QUALITY_EVALUATION_ENABLED=false、EMAIL_MODE=demo 啟動後端（RAG_MODE=document）。取得真實評估呼叫授權後才設 true 並重啟。不要設定 true 後誤以為只是唯讀查看。
6. 前端以 VITE_QUALITY_ENABLED=true、VITE_EMAIL_MODE=demo 與正確 API URL 啟動。啟動前確認8000／5173沒有其他程序；不要殺不明程序。
7. `/health`、`/tickets`、`/quality/summary` 都需檢查；空品質紀錄是正常，不是模型驗收成功。

本機只看新介面、不啟動評估的最短入口（同一PowerShell，原服務須先正常停止）：

```powershell
$env:EMAIL_MODE = 'demo'
$env:QUALITY_EVALUATION_ENABLED = 'false'
$env:VITE_EMAIL_MODE = 'demo'
$env:VITE_QUALITY_ENABLED = 'true'
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-demo.ps1 -Interactive
```

工具會沿用父程序的非秘密旗標，並在終端機取得DB密碼。此設定仍可由使用者動作觸發原本付費草稿生成；未授權時只開保存案件與品質空狀態，不建立／生成。**Replay 不啟用品質worker**。若要受控真實評估，另外取得授權後才把品質旗標改為true；不改原`.env`。

離線驗證不需正式 DB：在 backend 執行 `.\.venv\Scripts\python.exe -B tests/run_offline.py`。其 SQLite 僅驗證資料契約，不冒充 pgvector 實測。

PostgreSQL＋Fake evaluator 完整驗收入口（在專案根目錄）：

```powershell
.\backend\.venv\Scripts\python.exe -B .\backend\tests\run_postgres_quality.py
```

終端機安全輸入既有 rag_phase5 密碼；固定連線127.0.0.1:5433。每個測試建立自己的 quality_acceptance_ 隨機schema，使用schema_translate_map隔離所有ORM表；結束只清理自己建立的schema。不寫public工單或品質統計，不呼叫真實模型／Embedding／SMTP。若失敗不分享完整traceback或密碼，先回報PASS／FAIL／ERROR與總結。2026-10-08使用者實際執行7/7PASS，Agent另行唯讀確認測試schema已清理、正式品質表仍空、corpus完整；不是付費模型或雲端E2E驗收。

## 雲端部署順序（需另行授權）

### 已授權的本機一次性真實驗收

2026-10-08 Owner已批准最多1次query embedding、1次草稿生成、1次Azure評估；任一步失敗不重試。使用以下入口（不是獨立Azure連線測試腳本）：

```powershell
.\backend\.venv\Scripts\python.exe -B .\scripts\run-controlled-quality-demo.py
```

先確認server仍為document／EMAIL_MODE=demo／品質worker關閉。入口安全讀取本機既有模型設定，終端機輸入DB密碼；API先建立一張新的合成展示工單，再由既有Document workflow執行，僅在該程序啟用品質入列並定向處理此筆任務。不修改server設定，不發送／結案，不加入原evaluation fixture。

SDK邊界逐類限制最多一次並驗證Gemini attempts=1／Azure max_retries=0；記錄呼叫前即寫入 `artifacts/controlled-quality-20261008.json`。檔案存在即拒絕再次執行；失敗也不能刪除audit來重跑。Token缺失為null，SDK呼叫計數不冒充provider帳單。此輪已執行：TK-0031 embedding／draft成功，Azure RateLimitError，評估未完成；三次授權均已使用，不得再次執行，保留現有audit與失敗紀錄。

1. Owner 登入並批准建立免費專案，不選付費方案、不先綁超額自動付費。
2. Supabase：確認 pgvector 版本；備份本機資料，審查只含合成案件；批准後才 copy 到獨立展示 DB。不要重新 embedding。
3. SQL 資料需保留 Ticket、原始草稿、RetrievalRun、來源外鍵與3072維向量。驗證 PostgreSQL extension／欄位／cosine查詢後才做新增表 migration。
4. **Supabase Data API 不得繞過後端保護**：使用不暴露的 schema，或停用該專案 Data API／撤除 anon、authenticated 的應用表存取。後端專用最小權限 DB role；migration 權限另行授予。實際匿名 Data API 存取拒絕必測，不能只靠前端登入。
5. Render 使用 render.yaml 作為準備設定；單一 worker，品質與真實 AI 預設關閉。秘密只填平台後端設定。免費服務無 shell，migration 可由本機安全連到雲端執行，不塞入每次啟動流程。
6. Vercel 使用 vercel.json；先設定上述公開 VITE flags，再 build。VITE_* 全部會公開，**不得放密碼或 Key**。
7. 驗證匿名 API／docs 401、非展示寫入403、CORS 僅指定 origin、TLS、靜態 PDF 可開。不要使用真實客戶資料。
8. 另取得低量 AI 呼叫授權，啟用 DEMO_ALLOW_AI 與品質服務。記錄每次生成／評估呼叫、usage、延遲、失敗，不能失敗後偷偷重試。
9. 完成實際 E2E：建立→檢索→草稿→評估→人工編輯→模擬發送→主管紀錄，再測休眠喚醒。未完成前只稱「部署準備完成」。

## 免費方案可行性（查核2026-10-08）

| 平台 | 官方限制 | 展示對策 |
|---|---|---|
| [Vercel Hobby](https://vercel.com/docs/plans/hobby) | 個人、非商業用途；個人課程展示仍須符合條款 | 不當企業正式服務；不自行升級 |
| [Render Free](https://render.com/docs/free) | 閒置15分鐘休眠，喚醒約1分鐘；每 workspace 每月750小時；檔案不持久化 | 提前喚醒／測健康，所有資料放Postgres；保留本機備援 |
| [Supabase Free](https://supabase.com/pricing) | DB500MB、egress5GB、file1GB；最多2個active projects，閒置1週暫停 | 前一天確認恢復，人工備份；模型費用另計 |

Render bandwidth/build 超額可能計費或停用，依付款與 spend 設定；不能宣稱所有使用永遠免費。Supabase Free 不作正式備份保障。

[pgvector 官方說明](https://github.com/pgvector/pgvector)：vector 可保存至16000維，但一般 vector ANN index 只支援至2000維。現有3072維**精確 cosine 查詢**不需要 ANN 索引；不換模型、不降維。雲端版本與實際資料仍需驗證。

## 已知可靠性限制

免費主機休眠期間評估不執行；pending 保存在 DB，喚醒後續做。超時／中斷可能已計費，標記結果不明，不自動重試。共用帳密只適合小型合成資料展示，不是多使用者權限平台。日請求數不等於金額保證；需搭配供應商帳號額度與監控。

## 外部驗收仍需 Owner 的最小操作

- 確認既有 DB 容器已運行；本機安全輸入 DB 密碼（不要傳給我）。
- 本機三表與備份已完成；雲端需要另行批准合成資料 copy，在新目標DB執行 migration。
- 登入三個平台、確認免費條款與區域，另行批准公開部署。
- 批准固定次數的草稿生成／品質評估真實呼叫；目前未執行。
