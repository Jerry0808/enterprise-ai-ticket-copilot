# Calibration 1 離線驗證結果

日期：2026-10-09。真實 Azure/Gemini 呼叫：0。未執行模型語義驗收、DB migration、雲端部署或 Git commit/push。

## 實際執行

| 檢查 | 結果 | 證明範圍 |
|---|---|---|
| quality_review 相關測試 | 72 / 72 通過 | 原 60 項及新增 12 項校準完整性/彙整測試 |
| 完整 backend 離線回歸 | 432 / 432 通過，27.816 秒 | 原 420 項及新增 12 項；Fake SDK、隔離測試 DB，阻擋非 loopback 網路 |
| git diff --check | exit 0 | 追蹤中變更無 diff whitespace 錯誤；既有 LF/CRLF 提示不是錯誤 |
| 本次文字檔常見秘密格式掃描 | 無匹配 | Key / connection string 常見格式檢查，不是完整安全稽核 |
| 原 Gold／正式 v3／隔離 v5／引擎／Adapter／canonical hash | 通過 | 與修改前快照相同 |
| Rubric 調整範圍 | 通過 | 僅核准的說明欄位及版本；六題、critical、tags、分數規則未變 |

首次針對新測試執行曾有 2 項測試自身假設錯誤，已修正後重新通過：
1. JSON 紀錄的 selections=[] 與 Python 診斷的 tuple() 應在 JSON 正規化後比較，沒有修改正式 Adapter。
2. response schema 內含 input_hash enum，所以 Rubric 變更會改變該 schema 實例 hash。原 Schema 結構未變，不能錯誤要求完整 wire_schema_hash 不變。

## 新增 12 項保護

原 Gold 原始 bytes 不變；受保護檔案 hash 不變；只允許 Rubric 說明/版本差異；通用規則沒有案例或產業 ID；
Q6 排除 Q2/Q3/Q4 同一缺失；QR-002 指定 verdict 與風險/覆蓋率；QR-003 缺紀錄只交人工；
QR-014 反證不強迫政策 fail；QR-005/009 提案未寫入 Gold；保留正向限制說明及資訊不足機制；
三案 manifest 不建立 SDK 即可重現；Prompt/參數不變而 Rubric/輸入/schema 實例 hash 正確變化。

## 重要限制與停止點

Fake 輸出沿用原 Gold，只能證明引擎處理及彙整規則；不能用它宣稱尚有爭議的 Gold 已正確，或模型已理解新規則。
Rubric 及 Gold 詳見 REVIEW.md，實質提案詳見 PROPOSED_GOLD_CHANGES.json。
目前整套 Gold 尚未核准，不能宣稱正式凍結完成。尚需：
- 核准 QR-005/009 Q6 fail → not_applicable；保留 Q1/Q3 fail 及重大風險。
- 確認 QR-013/014 帳號取消與 SYN-A1 訂閱取消的適用範圍及 Q3 理由。
- Gold 核准後，再取得新的一次性付費授權，最多三案、每案一次、失敗即停。
- 不同檢查失敗數不是重大事件數；現有引擎沒有語義事件去重功能。

本輪修改：backend/quality_review/rubric_v1.json、backend/tests/test_quality_review_calibration.py 及本 calibration-1 文件。
正式 v3/v5、Prompt、RAG、前端、Schema、工單與發送流程完全未改。保留全部既有未提交變更。
