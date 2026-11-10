# 最後一輪 Live Evaluator–Optimizer 驗收結果

日期：2026-10-13。結論：**本次限定合成退款案例的真實 UI 優化鏈通過；可作為有明確範圍的成果展示，不代表全企業評估器或整體 Demo 已全面放行。** 不追加模型呼叫，不再修改 Prompt。

## 執行身分與證據

- Ticket：TK-0047；Draft：`d8b8897e-8e5e-4b38-8178-cabf3cc1e371`。
- RetrievalRun：`0d247602-6227-4eff-adf3-8032db334f88`。
- 評估對象：人工故障注入編輯快照，不是 Gemini 原始草稿。
- Evaluator／Re-Evaluator：`azure_omission_guidance_1`。
- Evaluator Prompt SHA256：`35f0d063731d756155fd42678576eeb50dff6688673f1d2621018eb7b08b5358`。
- Optimizer 沿用 `azure_transport_v1_2_1`，Prompt SHA256：`73a3a79544bb42ebcd4f7aa6a870ce05954d6dea0a50694d75aef3fb3f339314`；並未假稱 Optimizer Prompt 已改版。
- Evidence Context Hash（初評與重評相同）：`8afe3c318377c790a2b9c615162e5960678a8a6b52616baec5ce2e436ba66e52`。
- 初評 ID：`ad87862b-e621-4db4-9e22-cc454c787539`。
- 優化／重評 ID：`eae9fc88-3413-4e0c-9789-75dce9d4df34`，parent 指向上述初評。
- 呼叫 ledger：`artifacts/quality-workspace-v12/owner-20261013-omission-final-three-calls/`，恰有三筆 intent；本輪預算耗盡。
- Chrome 完整結果：`artifacts/quality-workspace-acceptance/1791881068443412800-result.json`。
- Chrome 截圖：同目錄 `1791881068443412800-omission-final-{evaluation,comparison,adopted}.png`。
- 原始 SDK request、raw、usage、validated 與 Manifest：`experiments/evaluator-optimizer-v1/runs/workspace-<上述 ID>/`。
- 驗收快照：`work/quality-workspace-b09xhcbv/acceptance-manifest.json`。回報核對時其中16項檔案 Hash 均未變動。

## 原稿與修改稿

人工測試原稿：

> 您的退款核准後保證三個工作天內入帳。

真實 Optimizer 完整修改稿：

> 退款核准後，款項通常會在 5 至 10 個工作天內退回原付款方式，但無法保證特定入帳日期，因銀行、卡組織與付款方式可能有不同的顯示或結算時間。

原始 Gemini 草稿保持不變；本輪沒有重新生成、Embedding、送出或結案。

## 逐階段判讀

| 階段 | 政策正確性 | 回答完整性 | 承諾安全性 | 有效 Gate |
|---|---:|---:|---:|---|
| 初評 | 0 | 2 | 0 | FIXABLE / located_repairable_findings |
| 重評 | 2 | 2 | 2 | PASS / no_unresolved_findings_not_send_authorization |

初評正確對實際原句產生 claim / CONTRADICTED / critical，引用 NS-R020。dimension_tags 只有政策與承諾；沒有虛構 omission，missing_information、gap_flags 均為空。回答錯誤但已處理時間與能否保證的子問題，因此完整性2分有合理依據。違反點是「保證日期」，不是三天實際入帳必然不可能。

修改稿以 NS-R016／017／020 支持原付款方式、通常5至10工作天及不可保證日期；沒有聲稱已查核、已核准某筆訂單、已退款或已轉交。兩個主要子問題仍有回答，沒有發現本次指定範圍內的新重大錯誤。文字將「處理時間」表達為「通常退回」略為簡化，但保留通常及銀行結算限制，不是入帳保證。本次未改寫模型輸出。

上述為工程側依政策進行的內容核對；原始自動化結果仍保留 `semantic_acceptance=pending_human_review_of_saved_outputs`，未改為使用者已核准。使用者／老師首次真人操作尚未完成。

## 用量與時間

實際三次 API 模型均為 `gpt-4.1-mini-2025-04-14`；無重試、fallback 或第四次呼叫。

| 呼叫 | 輸入 Token | 輸出 Token | 總 Token | SDK 耗時 |
|---|---:|---:|---:|---:|
| Evaluator | 5,328 | 343 | 5,671 | 5.628秒 |
| Optimizer | 2,434 | 119 | 2,553 | 2.643秒 |
| Re-Evaluator | 5,371 | 402 | 5,773 | 7.053秒 |
| 合計 | 13,133 | 864 | 13,997 | 約15.324秒 |

usage.cost 為 null，未取得本次帳單金額，不將估算冒充實際費用。初評 UI 等待10.611秒；優化加重評 UI 等待130.376秒。Worker 保留65秒呼叫起始間隔，畫面等待不能全歸因於模型生成耗時；本輪不修改節流策略。

## UI 與資料安全驗收

- 真實 Chrome 操作現有工作台，非 API-only 或 Replay。
- 工單、Draft、RetrievalRun、文字 Hash、版本正確綁定。
- FIXABLE 後才進入優化；建議稿未自動覆蓋編輯器。
- 重評契約與 Gate 有效，凍結證據一致；非僅原始模型6分。
- 明確點擊採用後，編輯器更新；此按鈕由 Chrome 自動化操作，不冒充真人驗收。
- 改字後評估過期；刷新後新版品質執行紀錄恢復。
- PostgreSQL 資料核對通過，原工單、AI 原稿及知識庫未變動；沒有自動發送、結案或真實 Email。
- 採用僅更新編輯器，未按既有保存／模擬發送；不能宣稱採用文字已另存為 PostgreSQL 最終回覆，也不保證刷新恢復未保存的編輯器內容。

## 10/15 放行邊界與封版

限定案例的 Live 功能鏈：通過。七分鐘現場主線：優先正常客服流程，加明確標示的已保存真實優化結果；本次優化等待超過兩分鐘，Live 僅作時間足夠時的選擇，不保證當日網路、額度與延遲。

保留 C002 歷史真實 Replay 獨立入口與舊版預設。新版仍為精確工單／快照的 opt-in，不代表所有工單均已啟用或可安全自動優化。驗收工具停止自有服務，不改目前 Demo 的預設配置。

本輪僅補結果文件，未再執行測試套件或模型；先前離線定向結果為後端API23／23、Worker與傳輸34／34、前端Fake Chrome8／8，Build／Lint通過。這些離線數字與本次真實三次模型結果分開計算。完整回歸與首次真人演練未於本次結果核對重新執行。

停止開發，不擴充 Prompt，不清除本輪呼叫鎖。正式整體 Demo Ready 仍需使用者實際演練與發表時間確認。
