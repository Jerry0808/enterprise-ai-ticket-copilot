# 工作台品質整合驗證證據

2026-10-13。正式政策、Gold、V1.2 Prompt／Schema 與原 `main.py` 凍結內容不變。

## 已執行結果

| 層級 | 實際結果 | 能證明／不能證明 |
|---|---|---|
| 完整後端離線 | 591／591，35.637 秒 | 程式回歸；不代表真實模型品質 |
| 原有完整前端 | 69／69，196.129 秒 | Fake HTTP + Chrome 的既有行為回歸 |
| 新面板定向 | 2／2，38.484 秒（最終修改後） | 精確版本過期、單次提交、編輯不鎖定、契約失敗無假分數 |
| Worker／V1.2 保存回放 | 9／9，4.805 秒 | 契約重驗、硬預算、不偷偷改 Token 上限；不是新的語義驗證 |
| ESLint | 通過 | 最終面板修改後執行 |
| TypeScript + Production Build | 通過 | `npm run build`，包含 tsc；新面板 lazy chunk 約 8.80 KB（gzip 3.67 KB） |
| PowerShell | start-demo 語法解析無錯 | 未冒稱密碼環境下完整啟動驗收 |
| Git diff check | 通過 | 既有 CRLF 提示不是空白錯誤；無 commit/push |
| Chrome + 真實後端 + 隔離 SQLite | 通過 | Web Form 真建案、C002 重播比較、沙盒採用、人工輸入、模擬發送、刷新保存 |
| Chrome + PostgreSQL | **通過：TK-0046 續驗** | 重播、人工選擇、人工填入回覆、模擬發送、刷新讀回；直接 SQL 持久化與 corpus 未變均通過。不是新的即時 AI 驗收 |
| 本輪即時 Azure | 1 次有效 API／契約；C002 **REVIEW，未通過 FIXABLE 語義驗收** | NS-R020 有檢出，但 policy_scope_gap 阻止優化；沒有重試 |
| 新 Gemini／Embedding | 未執行 | 原始 RAG／生成真實最新版仍待獨立驗收 |

## 離線指令

```powershell
# 從 backend/ 執行
.\.venv\Scripts\python.exe -B tests/run_offline.py

# 從專案根目錄執行
node --test --test-concurrency=1 tests/frontend/*.test.mjs
node --test tests/frontend/quality-eval-demo.test.mjs
npm.cmd run lint
npm.cmd run build
git diff --check

# 從 experiments/evaluator-optimizer-v1/ 執行
..\..\backend\.venv\Scripts\python.exe -B -m unittest workflow.test_workspace_bridge workflow.test_v12_real_replay

# 零費用重播 UI，隔離 SQLite；不是 PostgreSQL
.\backend\.venv\Scripts\python.exe -B .\scripts\verify-quality-workspace.py --offline-sqlite
```

69 項原有前端與新增 2 項分開執行，未宣稱曾以單一命令完成 71 項整批。測試使用既有 Chrome 與本機伺服器；正常 Windows 環境執行，沙箱暫存權限錯誤不冒稱程式失敗或成功。

## 可追溯結果

- 最後當前工單整合修復：完整後端 597／597、完整前端 74／74、其後新面板最終定向 6／6、Worker／回放 10／10；詳細修正與限制見 CURRENT_TICKET_INTEGRATION.md。
- TK-0041 **真實 Azure 當前原稿**：`1791875144355485000-result.json` 及 `-current-evaluation.png`，Run `3aae455c-d54f-4394-a4b9-383700d0f500`；API／契約／Python Gate／版本／刷新／無發送與原工單未變檢查通過。實際 PASS，2／2／2；1 次呼叫，4,948 input + 617 output = 5,565 Token，SDK 9,369.46 ms。模型未提示退款進度／退款資格用語偏移，保留人工覆核疑慮，非宣稱語義 Gold 已通過。沒有 Optimizer／Re-Evaluator，本輪不能聲稱當前工單該分支已驗收。

- 真實 PostgreSQL 續驗：使用者執行 `--prompt-db-password --resume-ticket 46`，回報 `status=passed`、`postgresql_persistence=true`、`corpus_unchanged=true`、`resumed_existing_ticket=true`。Chrome 紀錄：`artifacts/quality-workspace-acceptance/1791871676010790200-result.json`；隔離工作目錄 `work/quality-workspace-j5ing4bw/`。沒有新增工單、Azure／Gemini／Embedding 呼叫或真實寄信。品質結果讀自本機保存紀錄，工單最終回覆與模擬發送持久化於 PostgreSQL。

- 最終重播 UI：`artifacts/quality-workspace-acceptance/1791871259226737100-result.json`。
- 實際品質面板與比較：同前綴 `-evaluation.png`、`-comparison.png`。
- 本輪 live UI 未通過：`artifacts/quality-workspace-acceptance/1791864085493603300-result.json`，停止於 C002 初評，沒有進入優化／C008。
- 本輪真實模型原始輸入輸出：`experiments/evaluator-optimizer-v1/runs/workspace-ceeac47e-142e-4c21-a173-cc4a8b58cfc7/`。
- 新 UI 持久化結果：`artifacts/quality-workspace-v12/ceeac47e-142e-4c21-a173-cc4a8b58cfc7/outcome.json`。
- 真實模型：`gpt-4.1-mini-2025-04-14`；輸入 4,563、輸出 410、總計 4,973 Token；SDK 4,834.85 ms。API 未回傳實際帳單成本，`cost=null`；不虛構費用。
- 已保存的歷史成功鏈：`experiments/evaluator-optimizer-v1/runs/azure-v12-20261013-owner01/`。本輪重播不產生新的模型呼叫。
- 呼叫帳本：`artifacts/quality-workspace-v12/owner-20261013-four-calls/`，目前 1 筆 intent；不能刪除、重設或把本次 REVIEW 改成成功。

## 失敗與修正紀錄

- 初次完整後端測試由根目錄執行，產生 section_chunking subprocess 匯入路徑錯誤；依專案要求改從 backend 執行。另將新 Router 移出凍結 main.py，原 Hash 已還原，完整回歸通過。
- 初期 Chrome 偶發在 Vite 冷編譯 page.goto 超時，不是測試斷言通過。完整前端獨立循序重跑 69／69。
- 新 UI 測試初版漏 mock 既有規則工具 GET，產生未處理 Promise；補齊既有端點 fixture 後，2／2 通過，沒有放寬斷言。
- SQLite 驗收初期缺少 fixture 用的 document tables；僅隔離 SQLite 建立測試 metadata，正式 PostgreSQL 沒有新增表或 Migration。
- 重播測試須等歷史查詢完成，不能對已有結果的 disabled 按鈕再次點擊。現在重用既有結果，不自動重試付費操作。
- UI 截圖已檢視；修正新控制項以沿用既有表單樣式，精確採用已重評版本不誤標過期；再次人工改字仍正確標示過期。
- 使用者第一次 PostgreSQL 執行留下 TK-0046（`1791871204748615600-result.json`）。建案、初評／重評重播、NS-R020 及不覆寫工單均已通過，但驗收進行中開發者更新了 browser assertion，已建置的舊 UI 不包含新提示，因此斷言失敗。這是驗收版本混用，不能宣稱完整 PostgreSQL 通過。已在每次執行前固定 browser snapshot、記錄版本 Hash、建置後驗證來源未變，並新增只續驗匹配合成工單的 `--resume-ticket 46`，避免再次新增工單。

## 真實 PostgreSQL 驗收指令

```powershell
.\backend\.venv\Scripts\python.exe -B .\scripts\verify-quality-workspace.py --prompt-db-password
```

不加 `--live`。密碼隱藏輸入、不落檔。需要最後 JSON 同時為 `status=passed`、`postgresql_persistence=true`、`corpus_unchanged=true` 才能認定 PostgreSQL 路徑通過。工具建立並保留一筆合成工單與模擬發送，不修改知識、不刪資料、不停止正式 Demo。
