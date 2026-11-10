# V1.2 工作台整合驗收報告

日期：2026-10-13。分支：`codex/quality-eval-demo-integration`。沒有 commit、push 或部署。

## 放行結論

**整合已實作；TK-0046 的真實 Chrome／PostgreSQL 重播與 TK-0041 的當前原稿真實 Azure 初評 E2E 均通過。TK-0041 實際 Gate PASS，未啟動 Optimizer；不能宣稱當前工單即時完整優化鏈或評估語義可靠性已全面驗收。最新修復與證據見 CURRENT_TICKET_INTEGRATION.md。**

正式 `backend/main.py` 維持原始凍結 SHA256：`c132c1cf4f66dce8fc8e6fe1cf49dcf2de86ce0b4215d0490cd333d89fb87e7e`。品質整合改用獨立 `quality_demo_main:app`，只有明確啟用才掛載新路由；不恢復舊 v3/v5/quality_review_v1 API，不接自動評估。

## 已實作

- 手動評估、三維度分數與理由、逐項主張、Rule ID、版本、Token 與 SDK 延遲。
- 只有 Python Gate FIXABLE 可進入一次 Optimizer + Re-Evaluator；有退步或非 PASS 不開放採用。
- 精確文字快照、Draft ID、RetrievalRun ID、Hash、執行版本與來源識別。文字修改顯示過期，失敗不顯示假分數。
- 客服自行採用；不自動覆寫、發送、結案。評估等待期間原編輯器仍可操作。
- C002 獨立合成沙盒，以及明確標示的歷史真實執行重播。沙盒採用只改沙盒，不偷改目前工單。
- 實際工單評估須為已保存 Draft、同工單 RetrievalRun，且列入使用者確認的合成退款工單 ID 清單；未列入一律人工審查、零 Azure 呼叫。
- 本機、直接 loopback、Origin 與既有 Session 邊界；外部代理標頭拒絕。
- 持久化執行鎖、精確快照去重（包括失敗）、最多四次共用呼叫帳本、SDK 60 秒、輸出 4,000 Token、無重試／fallback。

## 真實 Azure：本輪沒有取得成功鏈

執行：`workspace-ceeac47e-142e-4c21-a173-cc4a8b58cfc7`，C002，一次呼叫。

| 項目 | 真實結果 |
|---|---|
| API 模型 | gpt-4.1-mini-2025-04-14 |
| 分數 | 政策 0／完整性 2／承諾 0 |
| 主張 | 明確指出日期保證違反 NS-R020；亦引用 NS-R017 |
| 結構契約 | 通過 V1.2 傳輸及內部驗證 |
| Python Gate | REVIEW / unresolved_evidence |
| 原因 | 模型同時輸出 policy_scope_gap；不擅自刪除該欄位或強制 FIXABLE |
| Optimizer / C008 | 沒有執行；沒有重試 |

這是語義／分類不一致，不是 API 或 Schema 失敗。模型理由仍把「通常 5～10 天」誤描述成三天事實上不符；真正明確錯誤是保證日期。已保存 raw、request、validated、usage、manifest，歷史成功鏈沒有被覆寫。

## 已完成驗證

1. 完整後端離線回歸：**591／591，35.637 秒**，包含 12 項新 API 安全／隔離測試。從 `backend/` 執行 `tests/run_offline.py`。
2. 工作台 Worker + 原始 V1.2 回放：9 項離線測試通過。不是新的語義驗收。
3. 真實 Chrome + 隔離 SQLite + 真實後端：C002 重播初評、優化重評比較、沙盒人工採用、人工填入合成工單、模擬發送、刷新回覆與評估保存皆通過。
4. 真實 PostgreSQL：使用者隱藏輸入目前密碼，續驗 TK-0046 通過。`postgresql_persistence=true`、`corpus_unchanged=true`，模擬發送及最終回覆已保存，刷新可讀回；沒有新增第二張工單、沒有模型呼叫或真實寄信。證據：`1791871676010790200-result.json` 與使用者回報的直接 SQL 驗證 JSON。
5. ESLint、TypeScript／Production Build 已通過。前端完整回歸及新面板定向結果見 `VALIDATION_RESULTS.md`。

## 重要邊界與未完成事項

- 品質執行紀錄存於 `artifacts/quality-workspace-v12/` 與實驗 `runs/`，**不是 PostgreSQL 品質資料表**；刷新／重啟可讀取檔案。工單最終回覆與模擬發送仍走既有 DB。沒有 Schema migration。
- 沒有重新驗收即時 Gemini/RAG；本輪不呼叫生成或 Embedding。原流程的測試不等同最新版真實模型驗收。
- C002 已保存成功鏈重播可用，不代表本輪新呼叫成功。C009 歷史語義失敗保留，不宣稱新引擎全面可靠。
- TK-0041 即時初評、版本過期與刷新 E2E 已通過；因 Gate PASS 未執行當前工單 Optimizer／重評／採用，該分支本輪仍未真實驗收。自動評估延期。
- 本輪只有 1 次新 Azure 呼叫。不能透過重設帳本、刪紀錄或反覆按鈕來取得預期結果。
- 檔案紀錄僅適用單一本機 Demo，不是多租戶品質平台。中斷工作顯示未知結果，不自動重試。

## 主要檔案

`backend/quality_demo_main.py`、`backend/quality_demo_api.py`、`backend/services/demo_access_service.py`、`experiments/evaluator-optimizer-v1/workspace_worker.py`、`src/components/QualityEvalDemoPanel.tsx`、`src/components/TicketWorkspace.tsx`、`scripts/start-demo.ps1`。

新增驗收與測試：`scripts/verify-quality-workspace.py`、`scripts/verify-quality-workspace-browser.mjs`、`scripts/quality-workspace-acceptance-server.py`、`backend/tests/test_quality_demo_bridge.py`、`workflow/test_workspace_bridge.py`、`tests/frontend/quality-eval-demo.test.mjs`。
