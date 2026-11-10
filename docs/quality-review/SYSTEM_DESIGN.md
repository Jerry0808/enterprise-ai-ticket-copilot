# quality_review_v1 系統設計
日期：2026-10-09。狀態：隔離引擎與離線驗證；未接正式服務、未經真實模型驗收。
這不是 v5 修補，也不取代正式 v3。所有自動判斷仍須人工確認。

## 1. 診斷：哪些是證據，哪些仍是假設
| 證據 | 原因／限制 | 新設計的回應 |
|---|---|---|
| `quality_evaluation_service.SelectedEvaluation` 與 `quality_contracts.SelectedReview` 各自要求四個維度產生 verdict | 相同主張會被不同維度重判；不能只靠計分消除矛盾 | 模型只答 Q1–Q6，四維度只引用這些權威結果 |
| v5 歷史正常案例：事實用 NS-R016/017/020，規則卻用 014/015 | 合法政策 ID 不等於適用；獨立維度選證據負擔過大 | 明確問題邊界及適用性解釋；固定案例驗收仍檢查政策相關性 |
| `V5_SHARED_POLICY_LIVE_ACCEPTANCE_20261009.md`：案例 2 新 Prompt 規則 uncertain、風險 pass，沒有 fail；兩項可判定得到 100/50% 覆蓋 | 缺乏紀錄與明確未遵守操作前提之區分不穩定；低覆蓋分數容易誤導 | Q2 無紀錄只能 uncertain；Q3/Q4 可按明確前提判斷，關鍵 uncertain 不安全、低覆蓋分數 null |
| `quality_task_service.process_one` 已有 DB claim、持久化 pending、預算及未知結果不重試 | 可靠性基礎可沿用，並非必須另建 queue | 未來 adapter 接既有任務機制，現階段不修改 |
| `quality_context_service` 已有角色、快照、hash、ownership 與遮罩 | 只證明快照內部一致，不證明外部紀錄真實或企業政策完整 | 沿用但不把它稱為身份驗證或完整政策查核 |
根因是契約粒度、證據適用性與不確定性邊界的設計負擔；模型能力也可能影響，但不能從上述單案證明更換模型能解決。

## 2. AS-IS 與 TO-BE
```mermaid
flowchart LR
  T[工單] --> R[既有 RetrievalRun]
  R --> D[保存 AI 原始草稿]
  D --> V3[正式 v3 四維度評估]
  V3 --> DB[QualityEvaluation]
  DB --> UI[現有客服／主管 UI]
  R -. 受控固定案例快照 .-> V5[隔離 v5 實驗]
```

```mermaid
flowchart TD
  C[客戶陳述：不是內部事實] --> B[不可變 evidence bundle]
  P[核准政策：文件／版本／條款] --> B
  F[可信內部紀錄：未取得就空白] --> B
  D[原始草稿與版本] --> B
  B --> Pre[ownership／hash／角色／大小檢查]
  Rub[版本化 Q1–Q6 檢查表] --> L
  Pre --> L[一次模型呼叫：每題一個判定]
  L --> Val[Python Schema／唯一題號／合法來源／原文 span 檢查]
  Val --> Sum[衍生 findings／維度參照／風險／覆蓋率]
  Sum --> Out[ReviewResult：目前只回傳，未寫 DB]
  Out -. 需語義驗收及另行批准 .-> Store[既有持久化任務 adapter]
  Store -.-> View[客服提示／主管統計／人工覆核]
```

## 3. 模組與責任
| 模組 | 已實作責任 |
|---|---|
| `backend/quality_review/rubric_v1.json` | 六題定義、critical、dimension_tags、門檻；目前待 owner 核准 |
| `quality_review_contracts.py` | 模型最小輸出與後端完整結果，extra forbid／strict／immutable |
| `quality_review_service.prepare_request` | 可信輸入快照、逐句位置、輸入 hash、受限 ID Schema；不檢索、不查 DB |
| `validate_selection` | 每題恰好一次、來源角色／歸屬、缺證據與 verdict 結構規則；不宣稱語義驗證 |
| `summarize` | 程式衍生風險、分數、finding 及維度參照 |
| `evaluate` | 一次注入 provider callback、安全失敗結果；沒有預設 SDK、重試、fallback、寄信權限 |
| `quality_review/fixtures.py` | 固定測試輸入與 Gold 比較，正式服務不引用 |
現有 draft provider 固定 InternalReply，不能把 ReviewResult 塞入它。未來小型 Azure adapter 可沿用 timeout、safe error、usage 技巧，不重用錯誤的回覆 Schema。

## 4. LLM 與 Python 分工
LLM：理解主張／適用性／政策含義／語義支持／缺少資訊。Python：只驗證可確定的格式、ID、角色、版本、原文位置與衍生規則。
Q2 狀態或已執行操作；Q4 未來承諾。Q1 不再重判這兩種操作。Q3 檢查適用限制是否遵循，Q5 只檢查回應問題，Q6 檢查必要限制／下一步是否缺漏。
Q3 與 Q4 仍可能同時指出同一句的不同缺失，不能宣稱所有語義重疊已消失。finding 按題唯一；四維度只是題目參照，不再新增判定。同一句涉及兩題時統計稱「失敗檢查項」，不稱兩件獨立違規。

## 5. 證據策略
- 重用 RetrievalRun 及 PolicySource／PolicyParagraph，不改向量與排序。原始案例保留完整原章節，不按照 Gold 裁成答案。
- G:來源:條款對回 document_key、section、version、authority；D:n 對回遮罩後原草稿的 start/end；F:Qn 僅來自可信 loader，C:Q1 是客戶自述。
- 現有 bundle 的 F 是可信呼叫者提供的文字，沒有業務紀錄外鍵驗證。**正式接入前必須新增 server-side loader：從可信 DB／外部業務系統驗證 record_id、版本、時間、案件歸屬，再建立 F 對照。禁止直接接受前端 F 或讓模型自證。** 本階段只有合成測試紀錄，未宣稱已接訂單系統。
- 來源合法性不證明政策適用。存在但不相關的合法來源可以通過格式檢查，固定 Gold／人工審查必須揭露這點。
- RetrievalRun 缺政策：uncertain／insufficient_evidence，不認定企業沒有政策。本次不建第二套 RAG。未來最小補充：由人工核准的 topic→policy clause 清單讀取同版本條款；需標記「生成來源／補充驗證來源」，不得靜默替換原來源。先用固定案例比較是否有用，尚未實作。
- 新企業需核准文件、適用條件／例外、可信內部紀錄的來源、critical 問題與人工 Gold；不能上傳 PDF 就宣稱可靠。

## 6. 契約及未來 API
現在只有 Python 函式 `evaluate(bundle, provider=...)`，未新增 HTTP route。模型輸出見 provider_schema.json；後端完整結果見 result_schema.json；example_fake_result.json 明確為 Fake。
未來沿用已授權 ticket detail 的 GET 品質端點，回傳 contract_version，再讓新 UI adapter 顯示 criterion_results。不可直接交給 v3 四維度 parser。尚未新增 API／UI。

## 7. 資料庫與任務：設計而非本次 DDL
```mermaid
erDiagram
  Ticket ||--o{ DocumentRagDraft : has
  DocumentRetrievalRun ||--o{ DocumentRagDraft : grounds
  DocumentRagDraft ||--o{ QualityEvaluation : evaluated
  DocumentRetrievalRun ||--o{ QualityEvaluation : evidence
  QualityEvaluation ||--o{ HumanReview_FUTURE : reviewed
```
真實現有表：`quality_models.QualityEvaluation` 以 ticket_id、draft_id、retrieval_run_id 關聯；result JSON、status、attempts、claim_token、usage 已存在；unique(draft_id,rule_version)。本次未建立任何新表或 Migration，未寫正式 DB。
整合方案：result JSON 保存新 envelope，rule_version 使用可追溯短版本鍵，其 manifest 對應 engine/rubric_hash/prompt_hash/provider/model_config；同 draft+同鍵只一筆。API 的原 claim 與預算需要版本分流，不能把新結果交給 v3 validate_evaluation。
正式重評需新鍵保存歷史，不覆寫舊結果。人工覆核未來 append-only 記錄 evaluation_id、reviewer、confirm/overturn/insufficient、reason、created_at；不修改原 verdict。本次未實作。
claim 在外部呼叫前 commit；pending 重啟可恢復；running 超時標 unknown，不自動重試，避免重複費用；對已知未送出錯誤可日後設有限、明確授權重試。本階段 callback 無持久化 claim，**不可直接拿來當正式背景工作器**。

## 8. 統計定義與 UI 整合門檻
同一選定版本，每 draft 最新有效結果一次；不同 rubric/prompt/model 分組，不混算。
- 工單數 count distinct ticket；草稿數 count distinct draft；執行次數 sum attempts；有效結果數 completed 且合法 envelope。
- 完成率 completed草稿／該版本應評草稿（pending/running/failed 都在分母）。
- 疑似重大風險比例 suspected_critical草稿／completed草稿，顯示樣本量。
- 待確認：needs_human_review 或 insufficient_evidence 草稿數；技術失敗另列，不能當零分。
- 各題失敗數 distinct(draft_id,criterion_id)，不能按 dimension_tags 展開後重複計數。
- 四維度數為同一 criterion 的視角，可交集；不得把總和稱獨立問題數。
UI 應顯示問題句、理由、政策／事實及缺漏；修改文字後標明只評 AI 原稿，不自動重評。no_obvious_issue 也永遠 requires_human_review=true。
主管及客服新畫面 **未實作**，正式 v3 UI 保持原狀。

## 9. 安全、成本與失敗
現有 PII 遮罩重用於輸入與模型理由；不是完整 DLP。拒絕未知 ID、cross-ticket 快照、過大資料；不默默截斷。輸入／Schema／Prompt 合計上限 60,000 字元，非 Token 估計或費用承諾。
未來 adapter 固定 allowlist 部署、後端憑證、timeout 60 秒、max_retries=0、輸出 Token 上限；無工具／fallback。usage 僅取真實 API（缺失 null），耗時僅 SDK。現在只有 Fake usage 映射測試。
前置資料無效時不呼叫 provider；回覆無效或 SDK 例外時 evaluation_failed、無分數，不回傳原始 exception／Prompt。不修改草稿、ticket、Send／Resolve。來源注入仍是概率性風險，Prompt 防線不等於已驗證能抵擋所有攻擊。

## 10. 官方參考（只借原則，不宣稱產品等同）
- [Microsoft 評估計畫](https://learn.microsoft.com/en-us/dynamics365/contact-center/use/evaluation-plan)：參考明確評估準則與計畫；文件屬 Dynamics 365 Contact Center，不將其全部說成 Customer Service 原生。
- [Zendesk QA scorecards](https://support.zendesk.com/hc/en-us/articles/8875998154906-Viewing-and-managing-scorecards)：參考具體評分類別。
- [Intercom monitor](https://www.intercom.com/help/en/articles/14170917-how-to-create-a-monitor)：參考先測試準則再監測。
本專題沒有複製其授權、產品功能或企業成熟度。
