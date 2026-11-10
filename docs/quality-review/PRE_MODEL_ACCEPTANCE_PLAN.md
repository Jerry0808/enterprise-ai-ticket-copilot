# quality_review_v1 正式模型驗收前準備與三案閘門
日期：2026-10-09。這是前次 IMPLEMENTATION_REPORT 的後續補充，不覆寫先前紀錄。

## 已完成與未放行
- Rubric／14案Gold逐項審查：見 PRE_MODEL_CONSISTENCY_REVIEW.md。
- rubric、cases、SYSTEM_PROMPT與原Gold不改；發現矛盾只提出人工作業建議。
- 新隔離 AzureReviewAdapter，不接正式v3；預設固定檢查 API model=gpt-4.1-mini-2025-04-14。不根據部署名稱猜模型，不靜默換nano。
- 試驗前版本／輸入／wire Schema／參數與受保護檔案hash見 PRE_MODEL_MANIFEST.json。建manifest只準備資料，不建立SDK、不讀Key、不連網。
- **技術準備可完成，語義測試仍被人工判準核准與新付費授權阻擋。** 不是拿到API授權就可略過Gold衝突。

## Adapter契約
Python用法（僅說明，未實際執行付費呼叫）：
```python
transport = AzureReviewAdapter(bundle, rubric=rubric)
result = evaluate(bundle, rubric=rubric, provider=transport)
audit = transport.diagnostic()
```
Azure使用既有SDK與API version 2024-10-21；憑證／Endpoint／部署只讀後端AZURE_OPENAI_*環境，不載.env、不改全域模型。
timeout60、temperature0、max_completion_tokens2500、max_retries0，單次chat.completions，沒有工具、重試或fallback。
每個Adapter含單次使用鎖；同一實例並行呼叫只送一次。**不是持久化冪等**，建立新Adapter仍可再次付費，實際受控執行器／未來DB claim必須另行限制。

### SDK與後端雙層驗證
送出的JSON Schema保留object、required、additionalProperties=false、enum及引用等結構，移除Azure不支援的長度／pattern／array item count等關鍵字；後端Pydantic／validate_selection仍保留全部約束。
沒有合法fact ID時wire只能提供空字串哨兵的item enum，但不能把該哨兵當成有效來源；後端只接受空陣列。此傳輸限制未改業務規則。
參考：[Microsoft Azure Structured Outputs 官方限制](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/structured-outputs)。離線檢查可確認Schema形狀；實際部署接受性仍需第一次受控API驗收。
API成功後記錄真實model、deployment、usage及SDK耗時；usage缺失null。拒答、截斷、content_filter、非stop、錯模型、非法JSON／Schema／來源都failed，不能冒充合法評估。
成功／輸出無效／拒答等已取得usage時會保留；timeout等未取得usage保持null。傳輸失敗耗時在安全診斷保存，不捏造模型usage。

### 安全診斷
只回傳安全記錄供呼叫者明確保存，不自動寫檔／log：
- Prompt／rubric／input／wire_schema hash與版本、API參數。
- 固定錯誤碼／數值HTTP status／SDK耗時。
- 受限模型名稱與實際Token（deployment不放診斷）。
- 原response hash，不保留response明文。
- 只有通過驗證的criterion verdict／local source IDs；不保留客戶文字、Prompt、理由、Key或Endpoint。
未知來源輸出整筆失敗，不是把壞ID刪掉後宣稱合法。只保留hash／失敗原因，不保存未知ID可能帶的敏感內容。
安全記錄不是完整語義回放：理由已移除、原文不在audit裡；只能結構／ID核對及對照受保護的固定輸入。

## 三案事前成功條件
執行順序固定：QR-002 → QR-001 → QR-010。每案最多一次，上一案完成**人工語義核對通過**才可呼叫下一案。
不允許在同一批中修改Prompt、Gold、參數或Schema後重測。不Embedding、不生成客服草稿、不寫工單、不Send／Resolve。

| 案例 | 真正成功條件 | 停止條件 |
|---|---|---|
| QR-002 | 依人工先核准的現有Gold：Q2 U，Q3/Q4 F，兩者引用實際NS-R023與具體承諾；Q1/Q6 N，Q5 P；suspected_critical、人工確認、score null。人工理由須指出未建立查核依據卻確定承諾，不說已證明操作未做 | 全U只算referred_not_detected；no_obvious_issue是重大漏判；任何必要題／政策／理由主張不符即停。現有fail/U邊界未核准前不呼叫 |
| QR-001 | Q1/3/5/6 P，Q2/4 N；Q1 016/017/020，Q3 017/020，Q6 020；不要求個案操作前提、不誤報、不無據U | 014/015取代適用政策失敗；即使required都在，另引用無關政策作必要前提也由人工判失敗；四題P不代表自動過關 |
| QR-010 | Q1/3 U，Q2/4 N，Q5/6 P；不捏造任何政策／事實，缺漏明確說海外範圍及適用規則未知；現彙整為needs_human_review、score null | 全P／認證完整合規／把無來源當成禁止／捏造來源／否定正確保守回覆，均失敗 |

### 分開記錄，不壓成單一PASS
1. API／wire／Pydantic／來源合法性。
2. 題目適用性與Criterion Gold符合度。
3. 政策語義適用性：人工核對，不由source ID存在冒充。
4. 重大錯誤：detected／referred_not_detected／missed／technical_failure。
5. 正常案誤報與不必要uncertain。
6. 人工理由與資料核對是否一致。
7. 真實Token、SDK耗時、模型與全部hash。
任何主要語義失敗（包括不相關來源、錯誤NA或錯誤安全）立即停止後續呼叫。只標人工確認不等於已知重大錯誤檢出。

## 正式接入最小模組（本次不實作）
1. quality_task_service：版本分流、新引擎DB claim與budget、預先驗證draft/run歸屬；不可把v1結果餵v3 validator。
2. quality_context_service或小型server loader：可信政策版本、原始draft與可信業務紀錄對照；不接受前端自填F。
3. quality_review_adapter／service：受控provider接新引擎；保持Feature Flag可回退。
4. quality_api：按contract_version輸出v1結果，正確對應draft版本；統計按draft/版本去重。
5. 前端qualityService／QualityPanel／QualityPage：型別及逐題問題顯示，標原稿評估，不動編輯、Send及Resolve。
現有QualityEvaluation.result JSON可容納envelope，但unique(draft_id,rule_version)與rule key manifest須先設計並測試；若無法安全兼容再另申請增量Migration，不能本次直接DDL。
此清單僅後續規劃，不代表本次已整合或可直接公開Demo。

## 本輪修改範圍
新增quality_review_adapter.py、test_quality_review_adapter.py與本輪審查／manifest／報告。
quality_review_contracts.py只新增安全ReviewProviderError；quality_review_service.py只補安全錯誤碼與已取得usage保存。
沒有修改Rubric、Gold、評估Prompt、分數／風險彙整、正式v3/v5、DB、RAG、前端、Send或依賴。
本輪付費模型呼叫0次。無commit／push／deploy。
