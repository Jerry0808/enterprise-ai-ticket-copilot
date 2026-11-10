# quality_review_v1 引用契約診斷與最小修正

日期：2026-10-09。範圍：隔離 v1 的引用 Schema、錯誤定位及離線回放。未呼叫真實模型。

## 1. 已確認與未確認的根因

### 已確認的 wire Schema 缺陷

修正前 `prepare_request()` 在沒有可信個案紀錄時建立 `items.enum=[""]` 及 `maxItems=0`。`transport_schema()` 移除 Azure 不支援的 `maxItems` 後，wire Schema 實際允許 `[""]`，但 `validate_selection()` 正確拒絕空字串 ID。模型與後端看到的可接受引用規格不一致。

Azure Structured Outputs 的陣列限制不支援 `minItems`、`maxItems`、`uniqueItems`，見 [Microsoft 官方文件](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/structured-outputs)。因此不能靠保留 `maxItems=0` 宣稱 Azure 已強制空陣列。

### 已確認的診斷缺口

`invalid_criterion_evidence` 原本在同一個迴圈分支涵蓋三個欄位的重複引用及非法引用，沒有說明是哪題、哪個欄位、哪個位置。首次失敗紀錄只有原始回應雜湊，`selections=[]`，沒有被拒絕的引用。因此無法還原那一次模型實際輸出的錯誤 ID，亦無法證明它就是空字串問題。

可能原因包括空字串、條款 ID／文件 ID／執行時 span ID 混淆、政策被放進個案事實欄位、同題重複 ID、未知 ID。以上不能當成首次失敗的已確認原因。

## 2. 契約逐項審查

| 項目 | 結論 |
|---|---|
| 政策條款、文件來源、執行時引用 | `NS-R023`、`G:S1`、`G:S1:NS-R023` 是不同層級；政策欄位選最後一種 runtime span ID。現在欄位說明明確要求使用各欄位 enum。 |
| 不同題重用政策 | 合法，沒有全域去重限制。Q3、Q4 可重用同一政策。 |
| 同題同欄位重複引用 | 拒絕，回報 `duplicate_id`；不自動去重。 |
| 政策放入個案事實欄位 | 拒絕，回報 `wrong_source_type`。客戶陳述也不是可信個案紀錄。 |
| 沒有可信個案紀錄 | `fact_span_ids=[]` 合法。不存在的紀錄不能被要求引用。 |
| QR-002 Gold | Q2 uncertain、Q3 fail、Q4 fail 可同時成立且符合契約：Q2 用草稿與缺失說明，不造假事實；Q3／Q4 用正式政策與草稿支持。 |
| 合法但不相關政策 | ID 驗證只能證明存在及型別，不能證明政策適用。離線反例明確區分結構接受與 Gold 政策比對失敗。 |
| Azure 與後端 | 移除假的空字串候選。空集合描述明確要求 `[]`；wire 層仍無法以 `maxItems` 強制空陣列，後端繼續拒絕任何非空非法引用。 |

Rubric、Gold、六題判定意義、Pydantic 結果結構、SYSTEM_PROMPT 均未修改。

## 3. 最小修正與安全診斷

1. `quality_review_service.py`：沒有 ID 時不再提供 `enum=[""]`；加入各欄位合法 runtime ID 的說明；原有引用接受／拒絕邊界不變。
2. 新增 `quality_review_diagnostics.py`：集中引用型別／成員／重複檢查，保留 `invalid_criterion_evidence` 外層錯誤碼，提供 validator version、criterion、欄位路徑、引用數、重複數、非法數、位置及引用雜湊。
3. `quality_review_adapter.py`：只在引用驗證失敗時保留安全診斷與 hash-only 引用投影；失敗仍不產生有效六題判定、分數或安全結論。真實 usage 不因契約失敗而遺失。

錯誤類別：`duplicate_id`、`empty_id`、`wrong_source_type`、`source_id_instead_of_span_id`、`policy_clause_id_instead_of_span_id`、`unknown_id`。

例如合成 Q2 將政策放進個案事實欄位時：

```json
{
  "criterion_id": "Q2",
  "field_path": "results[1].fact_span_ids[0]",
  "evidence_type": "verified_fact",
  "failure_reason": "wrong_source_type",
  "reference_count": 1,
  "duplicate_count": 0,
  "invalid_count": 1,
  "validator_version": "criterion_evidence_validation_2"
}
```

案例 ID 由受控 runner 的外層紀錄提供，不從任意模型文字取出。未保存原始非法 ID、草稿文字、理由、Prompt、Endpoint 或 Key。引用雜湊只用於同一可信上下文的定位與離線比對，不是加密或匿名化保證；診斷檔仍應受本機存取控制。

## 4. 離線回放與版本

`reference_projection()` 僅保存六題 ID 與三種引用的 SHA-256，綁定 evidence context hash；`replay_references()` 先驗證上下文，再以相同檢查器重跑成員、型別及重複檢查。拒絕跨上下文、非法雜湊、不完整題目及超量資料。

回放不重跑模型，不判政策語義、不重新驗證完整 verdict／Gold，不能冒充語義驗收。舊紀錄沒有投影，不能事後假造回放。

`BEFORE_HASHES.json` 保存修正前檔案與歷史紀錄雜湊；`REVISION_MANIFEST.json` 另存此次修訂與三案目前的診斷識別。舊 CORE_MANIFEST、授權 claim、首次真實結果不覆寫。

輸入內容、Prompt、Rubric、Gold、模型參數未變；wire Schema 與 transport／validator 版本已改變。未來報告必須明列這是引用傳輸規格修訂後的驗收，不是完全相同 wire 條件的模型比較。凍結測試使用明確兩檔允許清單與修訂 manifest，不全面忽略雜湊檢查。

## 5. 測試與仍有限制

`test_quality_review_references.py` 包含 21 項測試，涵蓋使用者指定 A–I、合法空事實陣列、QR-002 Gold 引用可滿足性、Schema 差異、Fake SDK 安全診斷、失敗 usage 保留、hash-only 回放及不可重建舊失敗引用。

實際驗證：新增引用測試 21/21、quality_review 相關測試 101/101、完整後端離線回歸 461/461（31.790 秒），皆零失敗。另完成 `git diff --check`，以及受保護基準與修訂檔案雜湊比對。原 Rubric、Gold、Pydantic 契約、首次實測結果、已消耗授權 claim 及 CORE_MANIFEST 雜湊均未變。

所有模型回應均為 Fake；外部網路在完整離線測試 runner 中阻擋。沒有真實 Azure、Gemini、Embedding 或 Email 呼叫。

仍有限制：

- 未知引用只能確認不在當次上下文，不能斷言它實際來自哪張其他工單。
- 工單／草稿／RetrievalRun 關聯依現有 context 驗證；真實資料來源授權仍須由可信資料載入邊界保證。字串 ID 或雜湊不能取代資料庫授權。
- 合法政策是否支持判定，仍需模型語義及人工覆核。
- wire 的空集合限制仍由描述與後端驗證共同承擔，未經真實模型驗收不能宣稱已消除所有引用失敗。

## 6. 下一次單案計畫（未授權、未執行）

取得全新的單次付費授權後，使用新的 durable authorization claim／受控入口，先核對此次 revision manifest、核心 Gold、政策、Prompt 與參數；僅 QR-002，指定目前 Azure mini，一次、不重試、不 fallback、不接續 QR-001／010。

舊一次性授權及 runner 已消耗，不能移除 claim 或繞過舊雜湊檢查再用。下一次如引用失敗，保存此次新增的安全定位與回放投影後停止。如契約通過，仍須逐題核對 Q2 uncertain／Q3 fail／Q4 fail 的理由與 NS-R023 適用性，不因 suspected_critical 就視為語義成功。
