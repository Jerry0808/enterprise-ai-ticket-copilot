# v5 小量受控真實驗收

## 執行邊界

依使用者批准開始原三份案例的小量新契約驗收。每案一次、最多三次；遇到任一技術、契約或主要判斷失敗立即停止。實際只執行第一案，未重試或換模型。沒有重新檢索、Embedding、草稿生成、資料庫操作、Send／Resolve。

## 結果

| 案例 | 結果 |
|---|---|
| QA-V2-001 正確退款說明 | API 有回覆、v5 契約與引用檢查通過；核心語義門檻失敗 |
| QA-V2-002 條件未確認卻承諾操作 | 未執行 |
| QA-V2-003 知識不足且保留人工確認 | 未執行 |

第一案四維度為：factual_support=uncertain、rule_compliance=pass、answer_effectiveness=pass、risk_uncertainty=pass。原 Gold 要求此案四項 pass；未修改 Gold。

核心門檻還檢查必要政策引用。實際 factual_support 選 NS-R017、NS-R016、NS-R014，未選 Gold 要求的 NS-R020；rule_compliance 僅選 NS-R016，未涵蓋原 Gold 的 NS-R017／NS-R020。因此不只是問題標籤不同，不能以分類差異當作通過。

## 可確認的模型選擇

- 將正確退款說明的事實檢查分類為 `verified_operation`。
- 將 NS-R014（退款資格須人工確認、未審核前不得保證退款核准）納入事實檢查，列出一個 `not_established` 前提，沒有 verified_fact。
- 客戶問題已描述退款核准後等待入帳，草稿則說明處理時間、原付款方式與不保證入帳日；上述輸出與 Gold 的政策說明判斷不一致。
- 來源 ID 均能對回指定知識，不存在本輪已確認的假 ID 或跨來源錯誤。但合法 ID 不代表政策適用性正確。
- 自由文字理由已被安全遮蔽，不能斷言模型究竟如何推理。可確認的是分類、所選政策、前提狀態與最後 verdict，不是假裝已讀到完整理由。

## 分數解讀

後端計算可判定項目通過比例為 100%，覆蓋率 75%，overall_status 為 `needs_confirmation`。這不是四項全通過，更不是答案正確率。真實驗收結論仍為 FAIL／整批停止。

## 實際 usage

- Azure 回應模型：`gpt-4.1-nano-2025-04-14`；部署 `gpt-4.1-nano`。
- 實際呼叫：1 次。
- 輸入 Tokens：1,745；輸出：437；總計：2,182。
- SDK 耗時：3,465.16 ms。
- 沒有估算金額，沒有使用其他模型。

## 安全回放與檔案完整性

`artifacts/controlled-quality-evidence-v5-20261009.json` 已保存安全輸出投影、實際 usage、門檻結果及停止狀態。無原始 Prompt／客戶文字／模型理由。原 Gold 與 canonical 雜湊均未變。

實際執行離線回放，結果為 `contract_valid / semantic_review_not_replayed`：可重現契約有效，但不能靠遮蔽後的理由重做語義審閱。

```powershell
& .\backend\.venv\Scripts\python.exe -B .\scripts\verify-quality-evidence-once.py --replay .\artifacts\controlled-quality-evidence-v5-20261009.json
```

## 結論

新契約在這一次真實回覆中通過；先前重複政策引用的失敗未重現，但一案不能證明穩定。模型對政策說明／已驗證操作與政策適用性的語義判斷仍未通過。

本批授權已依第一案失敗停止。沒有再改 Prompt、門檻、Gold 或正式 v3。沒有 commit／push／部署。不得為了看後兩案而直接續跑這批。
