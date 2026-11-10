# 10/15 正式展示封版：客服主流程

日期：2026-10-13（Asia/Taipei）。正式展示不包含 Azure 品質評估、Optimizer 或 Replay。保留程式與歷史研究，僅透過既有啟動參數關閉；本輪沒有修改產品程式或設定檔。

## 版本與可恢復保存點

- Git HEAD：`f6b3e1053f0caf4af7d9ef1b2191d816516b02fc`。這不是包含全部最新功能的 release commit。
- 盤點：31 個 tracked 檔案有既有修改；當時有2,978個未追蹤檔案，包含原始碼、測試、文件、研究與執行成果。主流程和品質整合都有尚未提交內容。
- 既有標籤：`v0.1.0`、`v0.2.0`，不能直接當成本次展示版本。
- 安全保存點：`C:\Users\Ethan\Documents\Codex\demo-freeze-backups\ticket-copilot-pre-freeze-20261013-175559\`。
- `files/` 保存3,194個檔案，89,420,654 bytes，來源與副本逐檔 SHA256 比對成功；`manifest.json` 保存清單、Hash、Git 狀態及 HEAD。`history.bundle` 通過 `git bundle verify`。
- `templates/` 另外保存兩份非秘密 `.env.example` 範本，Hash 與原檔一致。
- 排除秘密環境檔、依賴目錄、資料庫檔案與 dump；未刪除或覆寫原檔。這是原始碼與成果保存，不是 PostgreSQL 備份。備份只供本機恢復，不應公開上傳。
- 本輪新增的封版說明、Chrome唯讀覆核工具與證據另保存於上述目錄的 `freeze-addendum/`，有獨立Hash清單。
- 沒有建立新 Commit 或 Tag，沒有 stage／push。大量未追蹤成果尚未完成適合公開版本控制的逐項審查，故不盲目納入Git，也不把舊HEAD標成新版本。可恢復版本由bundle加檔案快照定義。

## 正式啟動與停止

在原專案根目錄執行：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-demo.ps1 -Interactive -SupportDemo -ConsoleCredential
```

不得加 `-QualityEvalDemo`、`-QualityEvalLive` 或 `-QualityEvalNewTicketDemo`。使用既有本機免登入模式，啟動時隱藏輸入DB密碼；不保存密碼、不改既有安全模式。

遇到「已有其他模式或舊版啟動紀錄」時，先正常停止，不刪紀錄或強殺程序：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\stop-demo.ps1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-demo.ps1 -Interactive -SupportDemo -ConsoleCredential
```

stop可能要求密碼以唯讀核對知識指紋；若失敗保留紀錄並停止，不強制繞過。工具不刪Docker容器、volume或歷史工單。

既有腳本會將 `ENABLE_QUALITY_EVAL_DEMO`、`QUALITY_EVAL_DEMO_LIVE`、受控品質建案開關及 `VITE_ENABLE_QUALITY_EVAL_DEMO` 設為false；入口為 `main:app` 而非 `quality_demo_main:app`。Email為demo，舊品質評估也關閉。Quality Worker只在實驗API建立Job後才啟動，正式入口未掛載該API。Azure不構成正式主流程依賴。

**注意：SupportDemo仍會在新工單保存後自動生成草稿，可能有Gemini Embedding／生成費用；刷新既有工單不應重新生成。** 不需要Azure，不等於完全不需要外部AI網路。

## 本次真實工單驗收

TK-0049：`10/15 封版主流程合成驗收`。問題：「退款核准後通常多久會退回原付款方式？銀行結算是否可能影響入帳時間？」全部為合成資料。

- 從實際 `/support` 提交，取得後端工單編號。
- 現有客服端找到同一張TK-0049，來源為Web Form。
- 正式Document RAG自動生成成功；保存的模型為 `gemini-3.5-flash-lite`。
- Draft：`b384de1d-bf12-478e-9c3f-30c1fd39be24`。
- RetrievalRun：`f36e9e9c-ce19-49e4-bf86-eb699011d01f`。
- 保存Top-5，但原始internal_reply只引用S1／S2，UI實際顯示2筆引用，不把全部候選當引用。
- 規則工具實際執行完成，明確表示未執行AI語義檢查。
- 客服人工修改後點擊「模擬發送並結案」，刷新後仍為resolved且最終回覆一致、不可編輯。
- 原始AI草稿保持不變；人工最終回覆另存。直接PostgreSQL唯讀SELECT核對上述Ticket、Draft、Run、模型、final_response與原稿保持一致。
- `/health`：ok、document、database_ready=true、email_mode=demo、quality_enabled=false。
- `/quality-demo/config`：404；UI的AI品質評估、Optimizer與Replay入口不存在。
- 本輪不呼叫Azure，不重試生成、不新增第二張工單、不實寄Email。

### 原始AI草稿

> 您好，感謝您的詢問。退款核准後，款項通常會退回原付款方式，處理時間通常為 5 至 10 個工作天。銀行、卡組織與付款方式可能會影響入帳時間，因此無法保證特定的入帳日期。若您有進一步的具體訂單需要確認，歡迎隨時告訴我們。祝您順心。

### 保存的人工最終回覆

> 您好，退款核准後，款項會退回原付款方式，處理時間通常為 5 至 10 個工作天。銀行、卡組織及付款方式可能影響顯示或結算時間，因此無法保證特定入帳日期。感謝您的耐心等候。

## 驗收層次與限制

| 項目 | 結果 |
|---|---|
| 完整建案→生成→人工編輯→模擬發送→結案→刷新 | 真實內建瀏覽器、正式FastAPI／PostgreSQL通過 |
| 真實Chrome | Playwright驅動Chrome唯讀開啟TK-0049、刷新、核對保存回覆與品質入口關閉，8項檢查通過；未在Chrome重建工單或呼叫模型 |
| 真實PostgreSQL | Docker內psql、default_transaction_read_only=on、SELECT通過；沒有Migration或資料重建 |
| Gemini／RAG | 本次新工單真實正式流程成功，非Replay；操作日誌 retrieval=690ms、grounded_reply=1669ms、workflow=2564ms。未另取得此次API完整Token／帳單紀錄，不推算成實測費用 |
| Backend定向測試 | `test_runtime_freeze.py` 8／8，14.278秒；隔離SQLite、沒有付費API。第一次執行90秒逾時不算通過；允許loopback後第二次具名執行通過，未改產品或測試預期 |
| 前端建置 | `npm run build` 通過，包含TypeScript檢查；品質模組檔案仍保留，開關關閉不代表實體刪除 |
| PowerShell | start／stop語法解析均0錯誤 |
| 完整回歸 | 本輪未執行，不引用過往測試數量作為本輪全量結果 |
| 首次真人／教室投影／完整7分鐘演練 | 尚未在本輪驗收；不宣稱全面DEMO_READY |

Chrome第一次覆核腳本錯誤要求已完成規則檢查後按鈕仍存在；產品實際會以完成結果取代按鈕。先加診斷確認失敗點，再根據QualityPanel現有生命週期改驗證保存結果；沒有修改產品、跳過規則工具或放寬品質入口關閉條件。失敗紀錄一併保留。

證據：`artifacts/demo-freeze-20261015/chrome-readonly-result.json`、`chrome-tk0049-resolved.png`；完整建立與人工處理步驟亦保留於本次對話的瀏覽器操作紀錄。

## 回退與發表備援

- 需要恢復主流程模式時，僅使用正常stop/start命令，不reset／clean／restore。
- Gemini當日失敗時，不盲目重試；開啟TK-0049或其他已保存且具有引用的案例，明確說明是歷史保存內容。TK-0049已結案，適合唯讀備援，不應為演示重新開案覆寫。
- 需要恢復原始碼時，先在新的空目錄由 `history.bundle` 建立獨立checkout，再依manifest將 `files/` 內容恢復到該副本，核對Hash。不要直接覆寫目前工作區；另行設定秘密環境與連線，不回復／刪除正式資料庫。
- 本輪已確認主流程可操作且品質實驗停用。停止功能開發；剩餘工作是首次真人Chrome全程與發表計時演練。
