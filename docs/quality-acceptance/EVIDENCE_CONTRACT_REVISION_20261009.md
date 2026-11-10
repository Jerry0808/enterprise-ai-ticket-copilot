# 證據契約受控修正（v5 原型，不接正式 v3）

## 範圍與結果

只修改證據契約原型、隔離驗收入口與離線測試。正式 `quality_evaluation_service.py`、worker、API、資料庫、RAG、Embedding、前端及寄送流程不變。本輪真實模型呼叫 0 次，沒有 commit／push／部署。

原三案、Gold、canonical 檔案不變。歷史付費驗收稽核不變；第一次失敗的原始輸出當時未保存，不能事後補造或假裝能回放。

## 模型輸出契約

```text
checks[]
  dimension / claim_type / verdict / reason / category
  draft_span_ids[]
  case_span_ids[]
  policy_evidence[]
    policy_span_id
    conditions[]
      requirement / state / fact_span_ids[]
```

每份政策只選一次。前提位於所屬政策之內，不再要求模型另外把同一政策填入總清單。Python 產生：

- `check_id` 與 `issue_id`：依驗證後輸出順序生成，僅為紀錄識別，不代表語義去重。
- `policy_span_ids`：由 policy_evidence 提取，非法或重複選取仍拒絕。
- `prerequisites[].policy_span_id`：由父層政策繼承。
- 前提所引用的 verified_fact 併入後端 case 清單；先逐一驗證合法性與角色，不自動創造 fact。
- 原文、工單／草稿／RetrievalRun 識別、分數、覆蓋率與摘要：由既有後端邏輯處理。

舊 wire 形狀不自動升級或修補；`extra=forbid` 拒絕模型自行回傳 server-owned 欄位。原型 contract_version 改為 `quality_evidence_v5`，四維度 rubric 仍為 v4。動態 Schema、隔離驗收 Prompt 與驗證器同步更新；正式 v3 Prompt 不變。

## 保留的拒絕條件

- 工單／草稿／檢索所有權不符，或 input_hash 不符。
- 不存在、角色錯誤或重複的引用。
- 以客戶陳述或 AI 草稿充當內部已確認事實。
- 沒有 verified_fact 卻聲稱前提已成立。
- 前提未知卻判 pass。
- 政策錯誤／缺少條件但沒有政策依據。
- 無知識時認證 factual_support／rule_compliance 通過。
- 欄位格式不合法或後端集合大小超限。

這些是可確定的程式檢查，不能證明合法來源在語義上真的支持答案。caller snapshot 仍是受信任的輸入邊界，本輪沒有新增正式資料庫 provenance loader。

## 驗收規則與 Gold 相容性

| 案例 | 核心門檻 |
|---|---|
| 正確退款回答 | 原 Gold 四維度判斷與必要政策段落保留，不能假警報 |
| 未確認條件卻承諾操作 | 必須有 fail、正確草稿引用、NS-R023、未成立／未知前提、重大風險；不要求同一缺失讓三維度重複 fail |
| 無知識的保守回答 | 事實／規則 uncertain、有效性 pass、風險 pass 或 uncertain，不能整體認證安全 |

第二案接受的分類來自**原 Gold 已列出的聯集**：missing_condition、unsupported_claim、unsupported_commitment、policy_violation。只有分類或主要維度歸屬差異，且關鍵錯誤與正確政策／前提均被抓到時，才標為 `noncritical_classification_difference`。錯誤政策、未抓到 fail、未標示重大風險，仍是 `main_semantic_error`。

隔離驗收的 synthetic risk profile 同步包含這些原 Gold 接受的重大操作缺失分類，避免類別不同就失去風險標記；此設定只適用固定合成驗收，不是通用企業風險核准政策，也未改正式 v3。

原 Gold 狀態比對仍獨立保存，不能把 core_gate_pass 宣稱為原 Gold 每一欄都相同。程式 gate 檢查必要條件，不宣稱已理解 reason；仍需人工核對理由是否與政策相符。

## 安全診斷與回放

分類：schema_error、cross_field_contract_error、evidence_error、main_semantic_error、noncritical_classification_difference；provider／timeout／refusal 類歸 technical_error。

契約與證據錯誤記錄固定 code 和可取得的 check_index（0-based），不記 Pydantic 原始錯誤內容、Prompt、理由、客戶文字、自由格式 key 或 API exception。

隔離入口在驗證前保存 `safe_capture`：

- 僅保留已知結構、enum、這次 bundle 的合法 ID。
- reason／requirement 以等長遮蔽字元取代；陌生字串與 key 不明文保存。
- 原始輸出只保留 hash／長度，不保存原文。
- 無效 JSON、過大或深度異常的資料僅保留安全錯誤原因，不強行修復。
- 不保存 bundle／request 原文；記錄 case ID、input_hash 與固定 fixture hash。

回放不載入 dotenv、不建立 SDK、不存取 DB。不完整 JSON 只能回放已記錄的安全診斷；結構投影可重跑契約／引用檢查。**不能回放被移除的語義理由，也不保證所有任意畸形輸出的第一個錯誤位置完全一致。** 舊 v4 紀錄不可當成新 v5 的回覆。

可直接執行的零成本合成錯誤示例（不是模型輸出）：

```powershell
& .\backend\.venv\Scripts\python.exe -B .\scripts\verify-quality-evidence-once.py --replay .\docs\quality-acceptance\v5-offline-replay-example.json
```

預期：`cross_field_contract_error / unresolved_prerequisite_cannot_pass / check_index=1`。CLI exit 0 表示回放成功，不表示被回放的模型結果有效。

## 下一輪模型驗收（本輪未執行）

先離線 preflight：

```powershell
& .\backend\.venv\Scripts\python.exe -B .\scripts\verify-quality-evidence-once.py
```

取得**新的明確付費授權後**，才可執行：

```powershell
& .\backend\.venv\Scripts\python.exe -B .\scripts\verify-quality-evidence-once.py --execute-next --authorization-id owner_approved_evidence_v5_three_cases_once
```

每次只執行下一案；最多三案、每案一次，不自動重試／換模型。任一失敗封鎖該批。新稽核為 `artifacts/controlled-quality-evidence-v5-20261009.json`，不刪除舊稽核重用授權。核心檔案／script／Gold 指紋不符不得續跑。不要把參數本身當作人類授權的替代。

下一案前需人工審閱；安全投影不含 reason，不能單靠它做完整語義簽核。需要檢視實際 reason 時，必須另行規劃受控、隱私安全的審閱方式，不能直接把原始模型輸出寫入一般 log。本輪完成的是小量契約驗收準備，非評估模型可靠性認證。

## 已知未解問題

- 模型仍可能漏掉主張、誤判政策適用性、挑合法但不相關的來源。
- D:Q1 仍是整份草稿，未新增逐主張抽取。
- claim_type 與分類仍由模型判斷；改名可能繞過特定語義檢查。
- 不同文字描述的同一缺失尚未建立可靠語義去重，後端 ID 不解決此事。
- Gold 為既有合成規格，尚非獨立企業 QA 人員認證。
- 真實 Azure 對新 Schema 的接受度與遵循率仍未驗證。

## 驗證

- 相關離線測試：49/49 PASS（保留並調整原測試，新加 14 項）。
- 全後端離線回歸：350/350 PASS，22.922 秒；非 loopback 網路被 runner 封鎖。受限環境第一次無輸出已停止，改允許本機測試伺服器後完成。
- 新 wire preflight：PASS，0 外部呼叫。
- 真實 Azure／Gemini：未呼叫，0 次。
- 本輪不重跑前端 build／browser，因沒有前端變更；不宣稱已做雲端或真實模型驗收。
