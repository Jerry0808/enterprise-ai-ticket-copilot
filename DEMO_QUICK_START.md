# 10/15 Demo Quick Start

1. 開啟 Docker Desktop，等待引擎就緒。
2. 在專案根目錄的 Windows PowerShell 執行：

   ```powershell
   powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-demo.ps1 -Interactive
   ```

3. 直接在同一終端機安全輸入 `rag_phase5` 密碼；不開憑證視窗、不保存密碼。
4. 等待 `READY`；不要在等待期間重複啟動。
5. 瀏覽器自動開啟。建立工單 → 載入示範資料 → 建立並開啟 → 產生 AI 建議 → 人工核對。勿寄信或結案。

備援 Replay（保存案例唯讀展示）：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-demo.ps1
```

直接搜尋保存的 EVAL-017 類退款成功案例，不呼叫 AI。切換模式前先停止展示。

停止：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\stop-demo.ps1
```

只停止工具自己啟動的前後端及其子程序；Docker、容器、資料卷不停止或刪除。Interactive 停止後會在同一終端機再次安全詢問密碼，唯讀確認正式知識指紋及 7／7／12／12 不變。

## 啟動前準備與疑難排解

- 工具使用現有 Vite 開發伺服器，不需現場 build（建置）或 install（安裝）。活動前確認 `backend/.venv`、`node_modules` 與原有安全 `backend/.env` 已準備；不改預設 RAG 模式。
- Docker CLI 找不到：確認 Docker Desktop 安裝；支援 PATH、標準 Program Files 或目前使用者 LocalAppData 安裝位置。不會自行安裝。
- Docker 尚未就緒：先開啟 Docker Desktop 再重試。
- 容器不存在：停止並找回原環境，不會建立空容器。只使用 `ticket-copilot-rag-phase5`，資料庫連接為本機 5433。
- 密碼一律在終端機安全輸入，不再開 Get-Credential 視窗。舊的 `-ConsoleCredential` 仍接受，但不必加。若舊腳本卡在隱藏視窗，先在原終端機按 Ctrl+C 取消再重啟。
- 密碼／唯讀檢查失敗：確認帳號及密碼後重新執行；密碼不保存、不寫入日誌，不讀 Docker 環境密碼。
- 連接埠身分檢查會核對啟動程序的路徑與啟動時間，並允許其存活的子程序監聽（Windows Python 虛擬環境使用啟動器）；無關程序或無法查驗的程序仍停止啟動。
- 8000／5173 被占用：人工確認原服務；工具不殺不明程序。
- 文件、啟用文件、章節、向量必須為 7／7／12／12；不符合即停止，不匯入、不重建。
- 工單 API 的 JSON 使用明確 UTF-8 解碼，避免 Windows PowerShell 5.1 在回應未標示 charset 時誤讀中文，導致保存案例主旨比對失敗；草稿與來源檢查仍保留。
- 缺少保存退款草稿與來源：停止，工具不呼叫 AI 補資料。
- 安全錯誤診斷在 `%LOCALAPPDATA%\TicketCopilotDemo\operations.jsonl`：僅有工單 ID、階段、狀態、延遲、例外類型及可取得的數字 HTTP 狀態；不包含提示詞、客戶內容、憑證或 traceback。舊的未保存錯誤不能由此回溯。此檔不在 repository，不能當作完整 audit trail。

  ```powershell
  Get-Content "$env:LOCALAPPDATA\TicketCopilotDemo\operations.jsonl" -Tail 20 -Wait
  ```

  2026-10-04 受控診斷：只對 TK-0027 的既有檢索紀錄送出一次 `POST /tickets/27/ai-reply`，沒有重新分析、查詢向量或檢索。API 503；該工單的 `grounded_reply` 安全紀錄為 `ServerError`、供應商 HTTP 503、`provider_unavailable`。失敗後停止，原檢索紀錄與 5 段來源保留，草稿仍未保存。此證據只確認本次供應商失敗，不追溯證明舊失敗，也不改變 Phase 11 狀態。工單時間回應已修正為明確 UTC（帶 `Z`），不改寫既有資料庫時間。
- 啟動紀錄存在：先執行停止工具。紀錄在 `%LOCALAPPDATA%\TicketCopilotDemo\processes.json`，保存程序 ID、啟動時間、執行檔路徑、模式與資料指紋，沒有密碼。
- 必要資料表不存在：停止，不讓後端啟動時自動建立缺漏資料表；請人工確認原展示環境。
- PowerShell 執行政策阻擋：依學校／個人電腦政策處理，不由工具改系統政策。不要使用系統管理員模式掩蓋問題。

### 安全與驗收邊界

工具只讀 SQL、`GET /health`、`GET /tickets` 及前端首頁；不呼叫 Gemini、Gmail、SMTP、Retrieval 或 Resolve。
Replay 後端使用 `RAG_MODE=document` 及 PostgreSQL 唯讀交易，只展示保存資料與本機編輯。Interactive 允許既有應用寫入工單、檢索證據與草稿；工具本身不生成、不匯入。正式知識／向量在啟動與停止時比較內容指紋；件數不變不等於內容不變。
Replay 比較所有 public 資料表指紋；Interactive 只比較 knowledge_document／knowledge_chunk（包含向量與 provenance），允許 application records 改變。不輸出資料列。
工具沒有 SMTP／Gmail 禁用開關，因此兩種模式都不點收信、寄信或結案。人工編輯仍只保留於工作階段，不新增保存 API。
密碼只短暫存在本工具與後端程序記憶體／環境變數；這不是機密保管庫。不要擷取程序環境或記憶體。

目前驗證狀態（2026-10-04）：Windows PowerShell 語法、程序身分拒絕、僅停止自有程序／子程序、UTF-8 HTTP 及離線資料檢查測試已通過。使用者以一般 Windows 終端機安全輸入密碼，Interactive 啟動顯示 READY；實際 `/health` 為 `ok/document`，工單 API 可讀。1366×768 真實操作只建立一張 TK-0026，提交一次 workflow；分析與檢索資料已保存，草稿生成未完成，失敗提示保留案件與 5 段來源，未重試。此畫面不能單獨證明供應商 HTTP 狀態碼，因此不將此失敗標成已確認 503。

另以保存的 EVAL-017 草稿驗證來源展開、退款政策及人工編輯；沒有重新生成該案例。原 25 個評估工單的 API 內容 SHA-256 在操作前後相同，新增展示工單不納入評估。一次 workflow 含分析、查詢向量、草稿生成三種邏輯外部操作；既有分析 SDK 可重試，沒有本次供應商層逐次計數證據，不將一次 workflow 宣稱成一次 Gemini HTTP 呼叫。

Interactive 停止後，原啟動紀錄已清除且前後端停止；停止工具只有在正式知識 7／7／12／12 與指紋驗證通過後才清除紀錄。使用者再次於終端機安全輸入密碼並確認 Replay READY。獨立檢查啟動紀錄為 `interactive=false`、兩個自有程序、`/health` 為 `ok/document`、前端 HTTP 200、保存退款案例有草稿及 5 段來源。資料共 26 張工單，其中原 25 張評估工單的內容雜湊仍相同。Replay 啟動前後全資料指紋檢查通過；沒有呼叫 AI 或寫入來探測唯讀能力。離線／瀏覽器回歸 47／47、工具 Python 測試 7／7、PowerShell 程序安全測試、lint、build、diff-check 通過。這不代表新的生成品質驗收通過；Phase 11 狀態不變。

以下為系統啟動後的展示操作，不修改產品功能、資料庫或 RAG 預設模式。
維持 TIME-BOXED DEVELOPMENT FREEZE WITH KNOWN EVALUATION LIMITATIONS（限時開發凍結，保留已知評估限制）。

## 展示前

- 使用原有安全啟動流程；若要展示文件來源，必須明確選擇既有 `RAG_MODE=document`，不改預設。
- 檢查後端 `/health` 回傳的 `rag_mode` 為 `document`；不要在不明模式下介紹來源。
- 開啟前端 `/tickets`。啟動工具不在檔案保存或擷取憑證。
- 選擇已保存、來源與草稿完整的合成退款案例。EVAL-017 的歷史成功草稿是可用展示證據，不是最新提示詞完整驗收。
- Replay 不建立、不生成、不重新檢索；Interactive 僅建立合成展示工單並明確啟動 workflow。兩者都不寄信、不結案。

## Live Presenter Flow（現場講稿）

1. 建立工單 → 載入示範資料 → 建立並開啟；preset 僅填表，不自動提交或生成。
2. 按「產生 AI 建議」：「系統現在會根據客戶問題，從企業正式知識中找相關依據，再產生一份可編輯的建議草稿。」等待時不要繼續點。
3. 完成：「這份內容仍不是自動寄出，客服可以先核對來源。」
4. 請老師：「可以幫我確認『5–10 個工作天』是從哪份公司文件來的嗎？」展開來源，再修改一句草稿，停在人工核對。
5. 若失敗：「外部服務目前無法完成請求，案件已保存。我切到保存的同類成功案例，繼續展示人工核對。」不要為成功反覆重試。

展示工單使用 demo.customer@example.com，與固定案例檔及 eval-xxx@example.com 評估工單分離。評估仍只使用固定 25 案，不因展示工單重算；Dashboard／Analytics 可包含新案件，不代表真實企業績效。
一個 workflow 包含 Analysis、query embedding 及草稿生成，不等於一次 provider call。Document embedding／generation 各一次；Analysis 保留既有 SDK retry 設定，本輪不改後端。
前端不自動重試或換模型。明確 503 可人工再試；網路中斷／逾時時，後端可能仍執行，需重新載入確認，暫停立即再次生成。

## 最終介面操作提示

- 儀表板現在叫「客服營運總覽」，從「需要人工處理」案件開始，不介紹優先度分布。
- 「建立新工單」可展示客戶資訊／案件內容分組。按「建立並開啟」只保存並開啟案件，不自動分析、檢索或生成；課堂展示不必真的提交。
- 知識庫直接看文件、版本、章節、頁碼；頁末「關於文件版本」可說明唯讀展示資料不是即時啟用清單。
- 統計遇到單一日期／通路會顯示件數摘要；「尚無已結案回覆可供分析」是誠實空狀態，不是產品故障。
- 自動化 Chrome 截圖為隔離測試；另已使用真實本機介面驗證建立、等待、失敗及保存成功案例。兩種證據分開，不把隔離資料宣稱為真實生成結果。

## 四頁三分鐘路線（演練目標，非實測時間）

1. `/` 儀表板：說明「待人工核對」是已有草稿、未結案案件，並非正式核准流程。不要把合成評估案件介紹成真實營運資料。
2. `/tickets` 工單：用搜尋找「重複扣款那筆說退款了，但錢還沒回來」，先讀原文、再讀草稿、展開一個來源、返回草稿並示範人工修改。這是已保存的 EVAL-017 歷史成功案例；本輪唯讀確認目前本機對應 `/tickets/1`，ID 不寫進 UI 邏輯，重建後仍用主旨與保存來源識別。
3. `/knowledge` 知識庫：展開「NovaShop 退款政策」，看版本、章節、頁碼及來源 PDF。說明這是凍結語料快照，非即時啟用清單。工單依據仍看當時保存的來源，不能用快照替代舊草稿證據。
4. `/analytics` 統計：說明案件通路、建立日期、已結案回覆來源及工單綁定文件。資料包含固定 25 張合成評估案件及另外建立的展示工單，沒有已結案回覆時會顯示無資料，不宣稱採用率／成效。

來源與章節使用可鍵盤操作的展開／收合；沒有上傳、編輯或發布功能。展示完停止操作，不追加新功能或外部驗收。

## 60–90 秒操作路線（演練目標，非實測使用者時間）

1. 選案件，讀「客戶問題」：這是第一手原文。
2. 讀「AI 建議草稿」：可以修改，尚未寄送。
3. 點編輯器下的「參考知識」，再展開一個來源：展示正式文件、版本、章節與頁碼。
4. 若要示範引用，展開「AI 原始草稿與內部來源引用」並點 `[S1]`：它指向來源，不保證這句話正確。
5. 點「檢視回覆」回到編輯器，修改一小段，說明內容目前只保留於工作階段。
6. 展開「對題／有據／可寄」提示，停在決策點，不點寄送或結案。

800px 以下先按「選擇工單」開列表；選擇後回到工作區。搜尋／篩選不會自行換案。
離開有修改的工單時需處理現有警告；不要把重新整理當作保存草稿。

## 上台只需說

「系統已從正式企業文件找到相關政策，並提供可編輯草稿。客服可以展開來源核對適用條件，最後仍由人員修改並決定。」

Document 模式的「產生 AI 建議」預設略過獨立案件分析呼叫，只執行查詢向量、文件檢索及草稿生成。既有摘要／分類以「案件輔助資訊（選用）」收合顯示；沒有資料直接隱藏，優先級不顯示。獨立分析 API 與 legacy workflow 保留，過往驗收紀錄中的分析呼叫數不是目前 Live Demo 流程。
沒有 AI 案件摘要的工單仍可展示來源與草稿。不要講工程階段、向量維度或檢索批次，除非被問架構。
Phase 11 最終驗收仍未通過；EVAL-013 條件跳躍與供應商 503 等限制見 [PRESENTATION_HANDOFF.md](PRESENTATION_HANDOFF.md)。
