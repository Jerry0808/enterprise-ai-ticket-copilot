# 雙角色 Demo 測試證據

> 最新封版證據：後端 579／579、前端 69／69，真實 PostgreSQL／Chrome TK-0043～0045 人工流程 PASS，AI／Embedding 0 次。完整限制與檔案見 [Runtime 封版報告](RUNTIME_REVIEW_FREEZE_REPORT.md)。以下內容按歷史版本保留，不替代新版驗收。

## 2026-10-10 本機免登入增量

### 既有 PostgreSQL 與運行中系統實測

本輪已使用 Codex 內建瀏覽器的兩分頁，完成 TK-0037 的真實表單建案、客服讀取、人工編輯、模擬發送與刷新保存；直接 PostgreSQL 核對一筆收據、文字一致、無 AI／檢索／品質評估／Email 發送紀錄。7 項 API 邊界檢查全部通過，重複發送 409、真正寄信端點 403。這是人工路徑，不是 AI 或真人首次使用驗收，也不宣稱本輪為 Chrome 測試。詳見 `artifacts/local-no-auth-live/TK-0037-acceptance.md` 與同目錄畫面證據。

- 後端完整離線回歸：485/485 通過；新增免憑證建立／刷新、非本機 Host／peer／代理／Origin 拒絕、真正寄信／直接結案禁用、設定錯誤 fail-closed、表單驗證與限流測試。
- 前端既有回歸：65/65 通過；lint、TypeScript／Vite build 通過。
- 真實 Chrome → 真實 FastAPI → 暫存 SQLite：同一瀏覽器兩分頁、無密碼欄位、真實建案、客服讀取、人工編輯、列表更新保留修改、模擬發送、刷新後最終回覆唯讀保存、重複發送 409 均通過。這不是 PostgreSQL 或真實模型驗收。
- 擴充人工發送驗收時，曾遇到 Vite 初次載入超時及隔離 SQLite 缺少 DocumentRagModel 資料表；測試已改為等待前端依賴準備完成、建立原服務所需的暫存表，最終重跑通過。未改正式發送邏輯或既有資料庫。
- 執行：`backend/.venv/Scripts/python.exe -B scripts/verify-demo-session-offline.py --local-no-auth`。
- 上述隔離測試外部 AI 呼叫 0、SMTP 0，未寫入既有 PostgreSQL。後續運行中實測另新增並保留 TK-0037 與一筆模擬收據（見本節前段）；兩種證據不混為一談。兩輪均未遷移或刪除資料。
- 本機免登入模式不提供使用者間或角色間權限隔離；僅限可信本機與合成資料。原受保護模式仍可用 `-ProtectedSupportDemo`。

日期：2026-10-09。外部 AI 呼叫：0。真正 Email：0。未部署、未 commit/push、未執行 Schema Migration、未刪除工單。

## 證據分類

| 類型 | 結果 | 邊界 |
|---|---|---|
| 完整後端離線回歸 | 480/480 PASS，0 failures/errors | `tests/run_offline.py` 封鎖外部 socket；暫存 DB／Fake 不代表真實 AI 或 PostgreSQL |
| 完整前端 Chrome／Mock HTTP | 65/65 PASS，0 failures | 包含收據主旨／再填一筆／提交碼不存儲；不以 Mock 回覆冒充真實模型 |
| 啟動檢查工具離線回歸 | 7＋3 PASS | 固定成功／失敗與隱私邊界，不證明外部服務可用 |
| lint／build／diff check | PASS | 換行格式提示是 Git 警告，非差異格式錯誤 |
| 暫存 SQLite＋真正 FastAPI／Chrome Session | PASS | 登入刷新、HttpOnly、獨立客戶拒絕讀取、登出撤銷；不是正式 DB |
| 真正 PostgreSQL＋FastAPI＋Chrome | PASS，TK-0033～0035 | 三筆人工路徑，沒有 AI/RAG 生成 |
| 目前版本真實 Gemini／Azure | 未執行 | 需新的受控付費授權；歷史驗收不替代本次 |
| 真人首次獨立全流程 | 未執行 | 使用者曾真實建 TK-0032 並登入，仍不等於完成全鏈 |

## 可追溯本機紀錄

- `artifacts/dual-role/browser-result-before-*.json`：保留第一次三案成功、最後 logout 失敗的歷史。
- `artifacts/dual-role/browser-result.json`：`existing_postgresql_records_and_session_recheck_no_ai`，重用三案，不新增工單；Session 重驗 PASS。
- `artifacts/dual-role/postgresql-result.json` 及 timestamp 檔：ticket_ids 33/34/35、postgresql_direct_sql=passed、corpus_unchanged=true、manual_path=passed、ai_rag=not_executed。
- `artifacts/dual-role/case-1-completed.png` 至 `case-3-completed.png`：真實瀏覽器的已結案畫面。
- `artifacts/dual-role/session-offline-result.json`：隔離暫存資料庫的 Session 驗證。
- `artifacts/dual-role/session-basic-control-result.json`：僅測試伺服器加回舊 WWW-Authenticate Basic 標頭的反例，agent_login 失敗；不當作交付測試通過。移除標頭後 Session 路徑通過。沒有分別量測 Chrome 原生提示與 HTTP auth 快取的內部行為，不對細節作未驗證推論。
- 紀錄不包含 API Key、密碼、完整 Prompt；合成案件內容明確標示。不得把此工具用於真實敏感客戶資料。

## 驗證指令

```powershell
# 後端：從 backend 目錄執行
.venv\Scripts\python.exe -B tests/run_offline.py

# 前端：從專案根目錄執行；逐檔避免 Vite cache 競爭
node --test --test-concurrency=1 tests/frontend/*.test.mjs
npm.cmd run lint
npm.cmd run build
git diff --check

# 不接正式資料庫的 Session 瀏覽器測試
.\backend\.venv\Scripts\python.exe -B .\scripts\verify-demo-session-offline.py

# 唯讀核對既有三案＋Session，不新增工單；終端隱藏輸入 DB 密碼
.\backend\.venv\Scripts\python.exe -B .\scripts\verify-dual-role-local.py --verify-existing --prompt-db-password
```

初次建三案工具使用 `--create-synthetic-records`，會真正新增並保留資料；本輪已執行，不需再跑。測試使用自有 18180／18173，不停目前 8000／5173 展示程序。兩個 BrowserContext 是真正工作階段隔離，但不冒稱已驗證使用者所有 Chrome 外掛或一般個人 profile。

## 直接 SQL 驗證

唯讀交易逐張核對 subject、channel=`web form`、status=`resolved`、final_response 完全一致、used_ai_suggestion=false；demo_submission=1；document_retrieval_run／document_rag_draft／email_outbound_delivery=0。知識文件與 chunks（含向量）前後指紋一致。

## 2026-10-10 真實 AI 單案補充

TK-0038 已通過真實 Web Form／運行中 API／PostgreSQL／模型／人工修改／模擬發送／刷新持久化驗收。Embedding 1 次、草稿生成 1 次；無重試、品質評估、SMTP。5 段候選只顯示 S1/S2 兩筆引用，來源內容經人工核對支持草稿。詳見 [完整證據](../../artifacts/local-no-auth-live/TK-0038-acceptance.md)。本次未重跑離線測試套件，未驗證其他模型情境或首次操作真人。

## 未放行條件（歷史紀錄，真實 AI 單案已由上方補充更新）

真實 AI 生成、當次引用適用性、正常／缺個案資料／知識不足的模型語義，以及真人首次操作仍須獨立驗收。不能因人工路徑與單元測試成功就宣稱十項 DEMO_READY 條件全部成立。

## 已修正的反例與最後重驗

1. 首次 PostgreSQL／Chrome 三案在 logout 結束前失敗；三案收據及最終回覆已存在。保留失敗紀錄，用 verify-existing 重查，不重建案例。
2. Session 401 原本帶 HTTP Basic challenge，與應用程式登入／登出混用；移除 challenge，不移除後端驗證。
3. 針對正常未登入 GET /demo/session 新增測試，修正前 9 項中 1 項失敗：允許 Origin 的401沒有 CORS 標頭。調整 CORS 至外層後完整480項通過，未允許 Origin 仍沒有 allow-origin。
4. 最後的暫存 DB／真正 Chrome 再驗加入「未登入不顯示假網路錯誤」，登入刷新與登出仍 PASS。正式 PostgreSQL 的直接 SQL 核對在 CORS 順序修正前已通過；該修正不改 DB／Ticket 邏輯，未再新增資料。
