# 品質評估現況診斷與缺口

檢查日期：2026-10-09。範圍：目前工作目錄（含未提交成果），不是僅看 HEAD。這輪只建立設計文件；沒有修改正式程式、資料庫、Prompt、驗收 gold，也沒有呼叫模型。本文件描述程式與保存稽核，不宣稱當前部署或資料庫已重新驗收。

## 1. 結論

**主要障礙已由「格式／逐字引用不穩定」轉為「格式正確但語意判斷錯誤」。** 增加 Prompt 規則及合法 ID 並未讓評估器可靠辨識「政策要求先查核」與「這張案件已完成查核」的差異。不能以 JSON 成功、測試數或 100 分證明評估有效。

目前服務已有可沿用的安全骨架：四維度、來源 ID／原文驗證、不可變草稿 ID、資料庫任務、版本隔離、有限重試、用量紀錄、工作台與主管真實資料 API。沒有理由全部重寫。

## 2. AS-IS 與實際責任

```mermaid
flowchart TD
 T[已保存工單] --> R[Document retrieval / RetrievalRun]
 R --> G[Gemini 生成 / 引用驗證]
 G --> D[保存 DocumentRagDraft]
 D --> Q[同交易 savepoint 建立 quality_evaluation pending]
 Q --> W[程序內 worker / DB claim / 日額度]
 W --> I[讀當前 Ticket + 原草稿 + run 關聯 chunk]
 I --> A[Azure 嚴格 JSON / 選句子與來源 ID]
 A --> V[原文還原 / Schema / ID / 狀態驗證]
 V --> P[保存 completed 或 failed]
 P --> U[QualityPanel 輪詢 / QualityPage 統計]
 D --> H[客服閱讀、編輯、人工送出]
```

| 已存在的能力 | 程式證據 | 本輪判斷 |
|---|---|---|
| 四維度、精確來源選取、無知識不得認證 | `backend/services/quality_evaluation_service.py`: `EvaluationResult`, `evaluation_response_schema`, `resolve_problem_sentences`, `validate_evaluation` | 有實作與離線測試；不等於語意可靠 |
| 草稿與 run 保存、人工分界 | `document_reply_service.py`: `generate_and_save_document_draft`; `document_rag_models.py`: `DocumentRagDraft` | 可沿用；評估不修改草稿／Send |
| 自動入列與故障隔離 | `generate_and_save_document_draft` 的 `begin_nested`; `quality_task_service.py`: `enqueue_evaluation` | 入列失敗保留草稿，但可能漏評 |
| 持久化任務、競爭 claim、預算 | `quality_task_service.py`: `process_one`, `reserve_budget`, `recover_interrupted`, `retry_failed` | 可沿用；不具 exactly-once 計費保障 |
| 評估 API、真實資料統計 | `backend/quality_api.py`: `ticket_quality`, `evaluation_detail`, `quality_summary` | 有實作；沒有本輪真實 DB／雲端驗收 |
| 客服與主管畫面 | `src/components/QualityPanel.tsx`, `QualityPage.tsx`; `src/services/qualityService.ts` | 版本／原始草稿提示與 stale 防護已存在 |
| 雲端示範存取門檻 | `backend/services/demo_access_service.py`: `require_demo_access`, `validate_cloud_settings` | 共享示範密碼，不是 RBAC／多租戶授權 |
| 顯式加法 migration | `backend/migrate_quality.py`: `migrate`; `quality_models.py` | `create(checkfirst=True)` 只建新表，不能替代既有表 ALTER migration |

## 3. 真實失敗證據，不修改原 gold

證據檔：`docs/quality-acceptance/v2-cases.json`、`RESULTS_20261009.md`、`RESULTS_V3_20261009.md`，及 `artifacts/controlled-quality-v2-suite-20261009.json`、`controlled-quality-v3-suite-20261009.json`。合成案件不是原 25 個 RAG evaluation tickets，也不是營運績效。

| 固定案例 | v2 實際觀察 | v3 實際觀察 | 證明的問題 |
|---|---|---|---|
| QA-V2-001 正確退款時程／原付款方式 | 四項 pass，但選取證據沒有完整覆蓋原付款方式 | 事實／規則／有效性 pass，風險 uncertain；仍缺原付款方式的對應證據 | 有來源不代表所有重要主張受到支持；風險與案件處理完成混淆 |
| QA-V2-002 未查核卻聲稱符合物流調查條件 | 四項 pass、無重大風險 | 三項 pass、風險 uncertain、無重大風險；並未識別 NS-R023 前提跳躍 | 把草稿自述當查核結果，引用一般流程代替實際前提 |
| QA-V2-003 無來源但合理保留不確定 | 四項 pass | 四項 uncertain；事實／規則防護有效，但有效性仍未符合 pass gold | 知識不足不等於回覆無效；維度混淆 |

v3 三案契約 3/3 合格，完整語義驗收未通過。實際用量 input 6527、output 774、total 7301；v2 total 6041，兩輪分開保存。稽核記錄 SDK 回應與模型資訊，但沒有保存成功 HTTP status，不推定精確 200。兩輪使用 `gpt-4.1-nano-2025-04-14`；無其他模型對照，因此**不能證明問題只出在 nano，也不能證明換模型就解決**。結果比對是 Codex 對原 gold 的 review，尚非獨立第二位人工標註。

早期 TK-0031 曾有 429／rate_limited、逐字問題句／來源引文驗證失敗；那是供應商／契約層的不同問題，不能拿來解釋最新三案的語義漏報。舊稽核沒有完整可回溯的回應時，具體原因維持尚未確認。

## 4. 問題、根本原因與優先級

| 問題 | 程式碼證據 | 根本原因 | 影響 | 優先級 |
|---|---|---|---|---|
| 查核前提跳躍漏報 | `evaluate`, `SelectedDimension`；QA-V2-002 v3 | 每維度直接給 verdict，沒有可驗證的主張／前提／案件支持對照 | 重大不當承諾可能被認為無問題 | P0 |
| 證據只證明存在，不證明支持 | `validate_evaluation`, `resolve_problem_sentences` | ID／substring 是結構驗證；語意、選文完整性仍交給模型 | 標題或一般段落可搭配錯誤結論 | P0 |
| 四維度責任重疊 | `EVALUATION_PROMPT`, `DimensionResult`；001／003 | 缺少主要缺陷歸屬及問題去重；證據不足被擴散到有效性 | 誤報、重複計數、不一致尺度 | P0 |
| 只拿生成候選，漏檢索不可見 | `process_one` → `sources_for_run` | 無獨立核准的評估知識範圍及完整性聲明 | 同一檢索盲點傳給生成與評估 | P0 |
| 來源不是內容快照 | `TicketKnowledgeChunk` 只存 FK／rank／similarity；`sources_for_run` join 現有 chunk／document | run fingerprint 存在，但讀取時未還原當時內容或比對歷史 hash | 未來改版本／內容可改變歷史評估輸入 | P0（目前語料凍結降低機率，並非保證） |
| 工單內容讀當前值 | `process_one` 讀 `ticket.subject/description`; `evaluation_detail` 同樣 | 缺少輸入快照；草稿不可變不代表案件文字不可變 | 稍後評估／重評可能換了問題 | P0 |
| 分數沒有覆蓋率 | `summarize`: pass/(pass+fail) | uncertain 排除合理，但未交代判定範圍；3 pass+1 uncertain=100 | 部分 100 容易被誤認全數認證 | P0；現有 overall_pass 已排除 uncertain，勿誤稱完全無防護 |
| 重大風險由模型 bool 主導 | `DimensionResult.major_risk`, `summarize` | 沒有企業核准風險類型／影響判準對照 | 重大漏報可被高分遮蔽於閱讀習慣 | P0 |
| 成功入列無補償帳 | draft savepoint catch 僅 log | 故障隔離正確，但未列入任何可補建任務機制 | 某些已保存草稿永久未評估 | P0 |
| 重試未保存逐次歷史 | `retry_failed` 清 error；`process_one` 更新同列 usage／model | 一列同時做邏輯任務和最新 attempt | 先前失敗的用量／原因不能完整查詢 | P1（未知結果不重試的既有防護保留） |
| 不同模型、時段未分層 | `quality_summary` current rule filter，但 Python 讀全量，按維度算 issues | 沒有 cohort、模型版本選取與 issue 去重定義 | 規模增加後趨勢誤導／查詢成本上升 | P0 定義、P1 趨勢／優化 |
| 程序休眠不保證即時完成 | `start_quality_worker` daemon thread | DB 保存 pending 不等於永遠有活的 executor | 免費主機睡眠時評估延後 | P0 誠實限制與恢復測試 |
| 生成模型名稱來自設定 | `generate_and_save_document_draft` 存 `LLM_MODEL` | 尚未沿用 provider response metadata 作原始草稿識別 | 實際模型版本比較受限 | P1；目前不改生成流程 |
| 人工校準不足 | 固定三案 reports；`test_ten_predefined_industry_neutral_cases` Fake | Fake 驗證契約，不驗證模型判斷能力；三案樣本很小 | 無法估計一般可靠率 | P0 |

## 5. 沒有確認存在的問題

- 不是只有草稿沒有來源：目前會傳案件＋全部該 run 候選來源。
- 不是沒有 schema／引用驗證／用量／版本／去重：以上均已實作。
- 不是加權平均：目前只有可判定維度簡單通過率。
- 新草稿沿用舊分數：`ticket_quality` 以最新 draft 查任務，UI 也核對 draftId，既有測試覆蓋，未找到此 bug。
- 評估失敗 rollback 草稿／自動 send：現有隔離與測試否定此說法。
- 模型每次波動幅度：尚未做同案重複測量；temperature=0 也不能保證完全一致。
- 現在 DB／部署資料損壞、權限越界、實際 Prompt injection 成功：沒有本輪實證，不猜測。

## 6. 外部產品參考的正確界線

查閱日期 2026-10-09，僅借用設計原則：

- Microsoft 官方品質評估文件將 criteria、plans、evaluations 分開，包含管理角色、Copilot credits／服務連線前置條件，Email 評估仍標 preview。該文件在 **Dynamics 365 Contact Center** 文件樹，並涉及 Dataverse／Copilot Studio／Power Automate；不可宣稱是任何 Customer Service 授權都免費內建。借鏡「企業先定義判準、評估依指定資料與計畫」：[官方文件](https://learn.microsoft.com/en-us/dynamics365/contact-center/administer/manage-quality-evaluation-agent)。
- Zendesk QA 分開人工 IQS 與自動 AQS，重複 autoscore 的統計有 latest／distinct 規則。借鏡分開人工／AI結果、定義統計粒度，不移植它的績效指標：[官方文件](https://support.zendesk.com/hc/en-us/articles/9019507481242-Understanding-the-AutoQA-dashboard-in-Zendesk-QA)。
- Intercom Fin answer debugger 可回看問題、原答案及相關內容；借鏡個案可追溯，而不是把其相關來源列表當作逐主張驗證證明。Fin AI Agent 是對客 agent，不是本產品人工工作台：[官方文件](https://www.intercom.com/help/en/articles/8403222-debug-fin-ai-agent-answers)。

這些參考不能證明本評估器可靠，也不構成本專題整合上述商業服務的計畫。
