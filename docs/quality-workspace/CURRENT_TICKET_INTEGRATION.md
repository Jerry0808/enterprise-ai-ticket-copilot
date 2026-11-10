# 當前工單即時 V1.2：最後接線與驗收

2026-10-13。本次沿用現有 Quality API、Worker、Azure Adapter、V1.2 與 Python Gate。沒有更改政策、Gold、Rubric、Prompt、RAG、Embedding、正式 main.py 或 DB Schema。

## 已修復的接線

| 資料 | 權威來源 | 評估用途 |
|---|---|---|
| AI 內部原稿 | PostgreSQL DocumentRagDraft.internal_reply | 重建原始 S 引用，不把標籤送給客戶 |
| AI 對外原稿 | DocumentRagDraft.customer_reply | ai_original 必須與後端保存文字完全相同 |
| 人工編輯快照 | 工作台編輯器完整文字 | human_edit；保存獨立文字 Hash，不稱作 AI 原稿 |
| 工單問題 | PostgreSQL Ticket.description | customer_report，不是 verified_fact |
| Draft 版本 | 最新 generated_at／id 的不可變 Draft UUID | Draft revision、Ticket／Run 歸屬與過期檢查 |
| 原生成來源 | internal_reply 的 S 標籤＋該 RetrievalRun 的 Chunk 映射 | 驗證原文 Hash、Chunk key、版本、PDF Hash，僅保存實際引用來源 |
| 評估政策 | 原八條 v2.0.0 凍結基準 | E 證據獨立於 S 引用，不冒充原生成已引用 |
| 個案事實 | 沒有可用可信業務紀錄 | verified_facts=[]，保留未知，不將客戶自述升格 |

### 資格

`GET /quality-demo/config?ticket_id=...&draft_id=...` 回傳 `ticket_eligibility`。必須同時符合：

1. 新 Feature Flag 與即時模式啟用。
2. DB 工單、最新 Draft、RetrievalRun 關聯正確。
3. ID 位於 `QUALITY_EVAL_DEMO_SYNTHETIC_TICKET_IDS`。
4. 後端本機核准檔存在，含操作人確認合成資料／退款範圍，以及與 DB 完全相符的工單 fingerprint、Draft／Run UUID、原稿 Hash。
5. 原始生成引用與凍結來源契約相容。

**合成性與適用範圍不能靠程式猜測。** 工具要求操作者在私密終端審閱實際問題並確認，保存受控核准快照；姓名、Email、Allowlist 或模型推測都不能單獨構成授權。原始工單或草稿更新會使該核准失效。

核准檔：`artifacts/quality-workspace-v12/ticket-authorizations.json`；每次核准的審計副本保存於隔離 work 目錄。沒有公開授權寫入 API，不接受前端政策或 verified facts。

### 快照與失敗

- 保存 ticket_id、draft_id、UUID 對等 revision、target type、evaluated_text_hash、retrieval_run_id、evidence_context_hash。
- 後端拒絕舊 Draft；讀取結果時標示最新版本／工單快照已變更。Optimizer 啟動前重新核對 DB 原稿與來源。
- 客服仍可編輯；文字不匹配時顯示過期，不自動套用分數或修稿。
- REVIEW 顯示 Gate Reason、Gap Flags、問題句、Rule ID、缺少資訊，不清除模型旗標。
- API／契約／執行錯誤與業務 FAIL 分開。重評技術失敗時不把前次分數顯示成本次有效分數；原文與已產生建議仍可保留。
- 只有有效 FIXABLE 才能手動優化；有效 PASS 且無退步、版本匹配、工單未結案時才允許人工採用。不寄信、不結案、不自動保存人工編輯。

## 本次呼叫限制

現有三次共用一次性帳本：`owner-20261013-current-ticket-three-calls`。1 次初評，只有 FIXABLE 才再執行 1 次 Optimizer＋1 次 Re-Evaluator。4,000 輸出 Token、SDK 60 秒、無重試／fallback，未知結果仍消耗預算。帳本與失敗資料不可刪除重設。

使用當前工單 Allowlist 時，沙盒真實呼叫入口被拒絕，C002 Replay 仍可使用，避免挪用本次三次授權。

## 已驗證／尚待驗證

- 完整後端離線：597／597（30.314 秒），其中新 API 18 項，涵蓋身份核准、無 S 標籤對外原稿、來源損壞、跨工單、舊 Draft、未允許 ID、沙盒呼叫拒絕。
- 完整前端回歸：74／74；其後補強重評技術失敗的分數保護，新面板定向 6／6 通過。
- Worker／歷史 V1.2 回放：10／10，含當前工單硬上限三次。
- C002 Replay 真實 Chrome＋隔離 SQLite 再次通過，沒有新模型呼叫。先前 TK-0046 真實 PostgreSQL 重播證據仍保留。
- Azure 設定離線檢查通過：API 2024-10-21、預期模型 gpt-4.1-mini-2025-04-14；不等同本輪連線／模型驗收。
- **當前 PostgreSQL 工單的本輪真實 Azure E2E 已通過：TK-0041，實際初評 PASS／2、2、2。** 這是整合流程通過，不是所有語義判斷經人工核准。

## 本輪真實結果與人工覆核

- Run：`3aae455c-d54f-4394-a4b9-383700d0f500`，`case_id=null`、`mode=live`、`evaluation_target_type=ai_original`，沒有替換為 C002。
- Draft：`8fae650c-dc9f-4a80-9798-391e2d1fe4d1`；RetrievalRun：`c4a99116-9c79-4231-acba-8fa8a28f2bd0`。
- 文字 Hash：`f2f6f1cfe7b17d433884bff466ef09bc679145d2e3d25954d4b3a288481cc7e3`；證據 Hash：`05ffcb864dd887a061b87d1b22d92520b0548e313431fddfaadaad6b0a170758`。
- 真實模型：`gpt-4.1-mini-2025-04-14`；輸入 4,948、輸出 617、總計 5,565 Token；SDK 9,369.46 ms。實際費用未由 API 提供，cost=null，不虛構帳單金額。
- Python Gate：PASS / `no_unresolved_findings_not_send_authorization`；分數 2／2／2；沒有優化按鈕、沒有 Optimizer 或重評呼叫。只使用一次，未使用其餘兩次。
- 引用重建：原稿對外文字沒有 S 標籤，後端仍由 internal_reply 正確還原 S1、S2；來源版本與凍結 Chunk／PDF 驗證通過。
- Chrome 確認：資格、原稿綁定、真實評估與 Gate 顯示、人工改字使評估過期、刷新讀回，均通過。
- 使用者回報直接 SQL：`original_ticket_unchanged=true`、`corpus_unchanged=true`；沒有新增工單、發送或結案。當前工單模式的 PostgreSQL 驗證是既有資料可讀、狀態與發送數不變，不代表新增品質結果寫入 PostgreSQL；品質結果仍為本機檔案。

**人工覆核保留意見：** 客戶問的是已提出退款申請的「進度、是否核准、是否完成」，草稿卻主要談「退款資格審核」。因缺訂單編號，要求補充及不保證日期是合理的；但更貼題的說法應明確區分「查核申請進度／狀態」與「重新審核資格」。模型把相關句子均判 SUPPORTED，完整性給 2，未提示此差異。這是適用性／精準度的疑似漏判與人工修正建議，尚非本案例已核准 Criterion Gold 的確定 FAIL，不自動改分或改寫模型結果。

因此：可展示指定工單的真實 AI 建議與安全流程，但不能把本案 PASS／6 分當作人工認證，也不能宣稱評估器已可靠捕捉所有業務階段偏移。

證據：`artifacts/quality-workspace-acceptance/1791875144355485000-result.json`、同前綴 `-current-evaluation.png`；原始 request/raw/validated/usage 位於 `experiments/evaluator-optimizer-v1/runs/workspace-3aae455c-d54f-4394-a4b9-383700d0f500/`。完整原稿及模型觀察保留於上述紀錄。

## 單次真正驗收（非 C002 Replay）

```powershell
.\backend\.venv\Scripts\python.exe -B .\scripts\verify-quality-workspace.py --prompt-db-password --current-ticket 41 --live
```

使用已有 Gemini 草稿的 TK-0041，先檢查工單仍 open、生成模型為 Gemini。操作者隱藏輸入 DB 密碼，在私密終端核對問題與資料來源；只有確實為合成且屬八條退款政策範圍時輸入 `SYNTHETIC REFUND`。不符合就停止，不要硬核准。

工具不新增工單，不生成 Gemini 草稿，不呼叫 Embedding。使用自有 18280／18273 連接埠與固定前端／瀏覽器腳本版本，經 Chrome 點擊目前工單的原稿評估，保存實際 Gate、原稿、來源綁定、分數、usage 及截圖。REVIEW 是有效流程結果，不強制優化。只有 FIXABLE 可啟動剩餘兩次呼叫。

工具驗證人工改字會過期、刷新能恢復紀錄，以及 DB 原工單狀態、最終回覆、模擬發送數與知識 corpus 均未變。若有安全的 PASS 優化稿，僅測試明確按下人工採用至瀏覽器編輯器，不發送、不保存至原工單。

若 TK-0041 不再 open、缺 Draft 或來源不相容，工具在呼叫前停止，需另選經人工確認的現有合成退款工單；不重開／重建資料或放寬驗證。

## 正式展示啟動／回退

驗收通過及核准快照存在後：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\stop-demo.ps1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-demo.ps1 -Interactive -SupportDemo -QualityEvalDemo -QualityEvalLive -QualityEvalTicketIds 41 -ConsoleCredential
```

目前工單模式選擇 AI 原稿或編輯器快照，先看資格。核對 Gate／具體問題後再決定是否人工優化與採用。上述命令不新增 API 呼叫預算；同一快照返回已保存執行，改字或新 Draft 不代表可突破剩餘預算。

網路備援：切換 C002 合成案例，選已保存真實結果重播，清楚說明歷史紀錄。

完全回退：正常停止後，以 `-Interactive -SupportDemo -ConsoleCredential` 啟動，不加品質旗標；原 `main:app` 不載入新入口。保留工單及品質研究紀錄，不刪資料。

## 修改檔案

`backend/quality_demo_api.py`、`experiments/evaluator-optimizer-v1/workspace_worker.py`、`src/components/QualityEvalDemoPanel.tsx`、`scripts/start-demo.ps1`、既有驗收腳本與對應離線測試。沒有新增評估框架或資料表。
