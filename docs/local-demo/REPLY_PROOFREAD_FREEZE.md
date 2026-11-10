# 回覆校稿前後比較｜2026/10/10 收斂版

> 後續決策已取代本交付：**NO-GO，正式 Demo 已移除人工評分與比較入口**。以下保留為歷史工程紀錄，不是目前啟用功能。最新真實驗收及處理見 `QUALITY_FINAL_GO_NO_GO.md`。

狀態：`IMPLEMENTED_MANUAL_COMPARISON_AI_SCORING_DISABLED`。

交付使用者明確允許的保守方案：**規則檢查＋人工三項品質分數＋修改前後比較**。不是已驗收的 AI 自動校稿／評分功能。這輪真實模型呼叫 **0 次**，沒有用歷史付費授權。

## 可操作的功能

- 既有 AI 草稿下方新增「回覆校稿 · 修改前後比較」，沿用 QualityPanel 與工作台視覺。
- A 使用後端保存的 AI 原始草稿；B 使用客服目前編輯文字。兩者各自可人工填三項 0、1、2 或待確認與理由。
- 分數定義：0 明確缺失、1 需修正、2 已滿足；證據不足為 null。三項均可評分才有滿分 6 的總分，否則顯示待確認；不把 null 當作 0。
- 可選人工註記：面向、實際原句、問題原因、建議修正文案、來源 ID。原句必須確實在該版回覆中，來源必須屬於本次 RetrievalRun；不自動補來源、不把合法 ID 當成語義支持。
- 保存時沿用引用／內部用語規則檢查；零引用只有條件式核對提醒，不直接判違規，也不當作 AI 語義檢出。
- 同一內容、相同評分及相同來源上下文重複提交，回傳同一保存紀錄；不同內容或評分建立獨立紀錄，不覆寫歷史。重複提交較舊的相同評分不會把歷史紀錄改成最新；畫面重新讀取後端排序。
- 顯示人工分數變化：上升、不變、下降或待確認。不同來源上下文不比較；新的內容不套用舊分數。
- 保存的修改稿可手動載入編輯區，必須先確認取代目前文字，沒有自動套用或發送。尚未按保存的文字及評分不承諾跨刷新保存。
- 刷新讀回保存紀錄；保留原稿、修改稿及註記版本。最多顯示最近 200 筆，更多紀錄未刪除。

## 保存與隔離

新增 GET／POST `/tickets/{ticket_id}/drafts/{draft_id}/proofread`，POST **只接受人工資料**，沒有可選 AI 模式或 SDK 呼叫路徑。

使用原有 `quality_evaluation`，無新資料表、無 Schema 或 Migration：

- `ticket_id`、`draft_id`、`retrieval_run_id` 維持原有關聯驗證。
- `rule_version` 使用 `reply_proofread_three_1:kind:content_hash:assessment_context_hash`，與 v3／v5／v1／既有規則結果隔離。
- `result` 保存 `reviewer_type=human`、三項分數與理由、人工註記、回覆原文、版本 UUID、UTF-8 SHA256、來源及客戶問題快照、來源上下文雜湊。
- 沒有可信個案紀錄時明確保存空陣列，不把客戶自述升格為已驗證事實。
- 人工總分放在這個版本的 JSON，不填入原 v3 的 0–100 `score`。舊統計／重試不處理人工紀錄。
- 保存不修改 Ticket 最終回覆、AI 原稿、工單狀態或模擬發送紀錄。既有人工發送責任不變。
- 本機免登入仍要求 loopback 與可信 Origin；受保護 Demo 仍要求原有授權。

## AI 能力準備與未完成項目

在同一小型服務新增三項分數／建議的 Pydantic 契約、固定 Prompt 與單次 Azure candidate，重用既有 Azure 設定、錯誤分類及個資遮罩。使用 `timeout=60`、`max_retries=0`、嚴格 JSON Schema、實際 usage、SDK 耗時及模型識別驗證。**沒有接到 API 或工作台，沒有啟用 AI 自動分數。**

既有極簡評估器的真實負面漏判、正面誤報仍未解決。不能推論三項評分契約自然改善模型理解。離線測試特別證明：錯誤草稿被 Fake 回傳全滿分且沒有問題，依然可能通過結構契約；Python 無法代替語義驗收。

固定準備：`reply-proofread-acceptance.json`，負面沿用保存的 TK-0042 Azure C、正面明確標為人工撰寫對照，兩者相同完整 S4／S5。包含 Prompt、Schema、輸入、來源雜湊及 API 參數；人工預期不放進模型輸入。

若未來另行核准，最低還需要兩案各一次真實 Azure 輸出並人工逐句核對：負面必須指出 H2 的真正原句及合理依據，正面不得誤報同一問題；另外核對三項理由、未確認分數、建議與來源適用性。不以 JSON、總分或引用存在代替語義驗收。兩案成功也不證明整體可靠，**本次不執行、不自動啟用、不再調 Prompt**。

## 實際變更

| 檔案 | 目的 |
|---|---|
| `backend/services/draft_quality_check_service.py` | 小型三項契約、驗證、總分及未接線 Azure candidate；保留舊判定及關閉開關 |
| `backend/quality_api.py` | 人工保存／歷史讀取、內容與證據上下文版本、防舊分數錯用 |
| `backend/services/demo_access_service.py` | 在原有安全限制下允許新的人工保存路徑 |
| `src/services/qualityService.ts` | 前後端人工契約與保存／讀取 |
| `src/components/QualityPanel.tsx` | 原稿／修改稿人工評分、註記、版本及差異；過期請求取消與防重 |
| `src/components/TicketWorkspace.tsx` | 接入現有草稿區，不改主要流程 |
| `src/styles.css` | 僅新增面板表單的基本響應式樣式 |
| `backend/tests/test_reply_proofread.py` | 13 項契約、Fake SDK、API 保存與權限驗證 |
| `backend/tests/test_quality_review.py` | 增量雜湊鏈確認授權共享 API 變更，原始基準不覆寫 |
| `tests/frontend/quality-interaction.test.mjs` | 瀏覽器比較、刷新、改字失效、人工載入與手機寬度驗證 |
| `tests/frontend/live-demo-interaction.test.mjs` | 既有 Demo 的離線 API fixture 支援新讀取路徑 |

`reply-proofread-change-manifest.json` 保留共享 API 的前後雜湊。正式 v3、隔離 v5／quality_review_v1、Gold、canonical、RAG／Embedding 及生成模型未修改。現有未提交變更保留，未 commit／push／部署。

## 驗證

- 後端完整離線回歸：**571／571 通過**，含新增 13 項。runner 阻擋非 loopback 連線，無模型計費。
- 前端完整回歸：**73／73 通過**，含新增的前後比較、保存後刷新、編輯後舊分數失效、確認後載入保存版本及 375px 無水平溢位。
- TypeScript／正式建置：通過。
- `git diff --check`：通過。
- API 保存／去重／刷新由 SQLite 整合測試驗證；新三項 JSON 的實際 PostgreSQL API 讀寫與重啟後真人工作台操作尚未實測，不冒充驗收成功。
- 瀏覽器自動化使用真實 Chrome＋攔截合成 API，不是實際 PostgreSQL 端到端，也不是真人首次操作。
- 真實 AI 語義評估：**未執行、未驗收、未啟用**。

可追溯指令與本機輸出：

```powershell
# backend 目錄；runner 阻擋外部連線
.\.venv\Scripts\python.exe -B tests\run_offline.py
# 專案根目錄；真實 Chrome、合成 API
node --test --test-concurrency=1 tests/frontend/*.test.mjs
npm.cmd run build
git diff --check
```

完整測試輸出位於 `work/proofread-backend-full.log`、`work/proofread-frontend-full.log`，沒有將故障測試的預期錯誤日誌算成驗收失敗；以測試 runner 最終總結為準。

## 一分鐘操作

1. 開啟**已存在、有保存 AI 原稿**的工單；不為這個展示建立新工單或重新生成，以免觸發原有 Gemini 費用。
2. 在「回覆校稿 · 修改前後比較」展開原稿評分，人工選三項分數、填理由；必要時填原句／建議／來源，按保存。
3. 在原有編輯區人工修改文字，再展開修改稿評分，人工評分並保存；查看差異及仍待確認項目。
4. 改一個字可看到舊分數不再適用；刷新可查看已保存版本，必要時手動確認載入。是否送出仍使用既有人工模擬發送。

向老師表達：「目前展示規則檢查、人工品質評分及版本比較；AI 自動分數因未達語義驗收門檻，沒有啟用。」

## 重啟

前端開發模式通常會自動更新；後端需依原有本機程序重新啟動以載入新路由：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\stop-demo.ps1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-demo.ps1 -Interactive -SupportDemo -ConsoleCredential
```

等 `READY` 後刷新既有客服工單。保持品質評估關閉與模擬發送，不需要更換模型設定或執行 Migration。`QUALITY_EVALUATION_ENABLED=false` 關閉的是既有自動評估，不會關掉這個人工比較區。若保存／讀取失敗會顯示錯誤，不能當作已保存。

封版邊界：本輪到離線驗證及人工比較整合為止，不繼續增加功能或付費試驗。
