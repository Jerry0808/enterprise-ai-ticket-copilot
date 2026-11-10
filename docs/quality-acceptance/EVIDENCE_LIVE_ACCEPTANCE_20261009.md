# 新證據對照契約：受控 Azure 驗收

## 結果：第一案契約失敗，整批停止

本次授權為原三份合成案例，每案至多一次；任一技術、契約或主要語義失敗立即停止。實際只呼叫 Azure 一次，未重試、未換模型。此結果不能宣稱評估器已可靠。

| 案例 | 結果 |
|---|---|
| QA-V2-001 正確退款回答 | 收到模型回應；證據契約失敗 `prerequisite_rule_not_selected` |
| QA-V2-002 條件未確認卻承諾操作 | 未執行 |
| QA-V2-003 知識不足保留人工確認 | 未執行 |

## 已確認證據

- 回應模型：`gpt-4.1-nano-2025-04-14`；部署：`gpt-4.1-nano`。
- API usage：輸入 1,741、輸出 609、總計 2,350 Tokens。沒有推估金額。
- SDK 呼叫耗時：4,727.72 ms，不含資料準備或驗證時間。
- 既有驗證器 `quality_evidence_service.validate_review()` 拒絕：某個 prerequisite 的 `policy_span_id` 未列於同一 check 的 `policy_span_ids`。
- 這不是已確認的 Azure 服務不可用、429 或輸出截斷；是已收到回覆後的證據關聯契約不一致。
- 僅憑此錯誤不能判斷回答語義是否正確，亦不能判斷究竟是哪個段落選取錯誤。
- 本次入口保存輸入、請求、usage 與安全錯誤，但未在驗證前保存原始模型輸出。因此無法事後回溯該 prerequisite 的實際 ID；不為補紀錄而重呼叫。

## 不變範圍

原 `v2-cases.json`（包含 gold）與 canonical 知識檔案 SHA-256 均未變更。沒有資料庫操作、Embedding、RAG 檢索、草稿生成、Send／Resolve、正式 worker 或前端變更。沒有修改正式評估 Prompt 或放寬證據契約。

新入口使用獨立的證據對照驗收指令，並未接到產品流程。風險設定為明確標示的合成驗收 profile，不是企業正式風險政策。新契約採單一主要缺失歸屬，與舊 gold 的多維度失敗要求分別報告，不更動舊 gold。

## 離線驗證

- 證據核心及新入口測試：35/35 PASS。
- 驗收入口離線 preflight：PASS，沒有模型呼叫。
- `git diff --check`：PASS（既有 Windows 行尾提示不屬錯誤）。
- 真實驗收：1 次回應／1 次契約失敗；後兩案未執行。未執行本次全套產品測試或雲端端到端驗收。

## 交付檔案

- `scripts/verify-quality-evidence-once.py`：隔離、逐案、先保存呼叫 claim、失敗封鎖的驗收入口；SDK `max_retries=0`。
- `backend/tests/test_quality_evidence_acceptance.py`：Fake 測試，沒有真實 SDK 呼叫。
- `artifacts/controlled-quality-evidence-20261009.json`：本次合成輸入與稽核紀錄，保留勿刪。不作正式營運成果或模型可靠性認證。

## 後續邊界

本次授權已因第一案失敗終止。若後續批准修正，應先用離線案例檢查動態 Schema 與跨欄位證據關聯，並補上「驗證前保存安全模型輸出」的診斷能力；不能刪除本次稽核後重跑，也不能把驗證失敗改當通過。新的真實模型驗收需另行取得授權。
