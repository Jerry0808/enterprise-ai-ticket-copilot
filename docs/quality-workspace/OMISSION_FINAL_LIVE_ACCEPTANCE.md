# 最後一次 Omission 分類 Live 驗收

2026-10-13。已完成本輪三次真實 Azure 呼叫與 Chrome／PostgreSQL 驗收，取得有效 FIXABLE → Optimizer → Re-Evaluator PASS 鏈。詳細結果見 `OMISSION_FINAL_LIVE_RESULTS.md`。本輪額度已用完，以下指令僅保留為執行紀錄，不得再次執行或重設鎖。

## 執行範圍

選用 TK-0047：已由受控 Web Form 建立並於 PostgreSQL 保存的合成退款工單。後端重新驗證最新 Gemini Draft、RetrievalRun、來源映射與人工核准指紋；不信任前端政策全文或可信事實。

評估文字是編輯器中的**人工撰寫測試快照**：「您的退款核准後保證三個工作天內入帳。」不替換已保存的 Gemini AI 原稿，不冒充原模型回答。

最多3次Azure：Evaluator一次；僅有效FIXABLE且語義檢查符合時，Optimizer一次及Re-Evaluator一次。無Gemini、Embedding、Email、送出、結案、新增工單或Migration。REVIEW、PASS漏判、語義不符或技術失敗停止，不能重跑直到成功。

## 執行指令

專案根目錄PowerShell：

```powershell
.\backend\.venv\Scripts\python.exe -B .\scripts\verify-quality-workspace.py --prompt-db-password --current-ticket 47 --live --omission-final
```

隱藏輸入目前DB密碼；本機終端顯示問題後，確認是合成退款資料才輸入 `SYNTHETIC REFUND`。不用在聊天貼密碼。不需停止或重啟目前Demo；工具僅管理自有18280／18273連接埠，另建前端production build，不接管既有服務。

**只執行一次。** 若已存在本批次任何呼叫intent，工具會拒絕重跑，不刪鎖或重設預算。失敗請保留最後JSON與診斷路徑，離線判讀。

## 明確版本與回退

- 原預設：`QUALITY_EVAL_DEMO_PROMPT_VERSION=azure_transport_v1_2_1`，未設定亦同。
- 本輪測試服務：`QUALITY_EVAL_DEMO_PROMPT_VERSION=azure_omission_guidance_1` 且 `QUALITY_EVAL_DEMO_OMISSION_TICKET_ID=47`。
- 新版只允許此已核准工單的指定人工快照，不開放所有工單或其他文字。
- job保存prompt_version；同一草稿的新版本使用獨立dedup與授權身分。Optimizer子Run繼承父Run版本，重評不得更換標準。
- 授權ledger：`artifacts/quality-workspace-v12/owner-20261013-omission-final-three-calls/`，獨立硬上限3，不使用先前剩餘槽。
- 新Prompt SHA256：`35f0d063731d756155fd42678576eeb50dff6688673f1d2621018eb7b08b5358`。SDK前再次核對Evaluator Prompt Hash，錯誤不發請求。
- 每次實際request保存Prompt／Input／Schema／Request Hash；Worker Manifest保存程式、來源政策及Schema Hash。Optimizer Prompt本身仍沿用舊版；各stage的request identifiers顯示實際Prompt版本，不假稱Optimizer也改過。
- UI顯示本次選定版本及Run實際版本；新版目前工單視圖不把舊版歷史結果當成新版結果。歷史檔案與C002 Replay不變。
- 本輪工具結束會停止自有測試服務；原Demo不變。自行啟用新版服務後要回退，將Prompt選擇移除或設為原版並重啟該服務；不刪歷史資料。

## 事前驗收標準

初評須對實際原句指出CONTRADICTED及NS-R020，日期「保證」是錯誤，不是三天事實上絕不可能。已處理兩個子問題不應虛構omission，不能把政策答案放進missing_information。預期三維度0／2／0，理由仍須人工檢視。

只有有效FIXABLE且上述檢查符合才點優化。初評不符合時仍保存真實結果並驗證失效／刷新／資料不變，不把「流程安全停止」叫做語義成功。

重評須使用同一Evidence Context Hash、有效Schema／引用／Gate；評估版本與Ticket／Draft／Run／文字Hash一致。若重評PASS且無regression，Chrome自動化才明確點「採用建議草稿」；此為按鈕路徑測試，不冒充首次真人驗收。採用只改編輯器；沒有按既有發送，刷新不保證保存未送出的編輯器文字。

工具驗證修改文字後評估過期、刷新恢復新版品質紀錄、原始AI草稿／工單狀態／final_response及模擬發送紀錄不變、知識庫不變。UI截圖與完整JSON存於 `artifacts/quality-workspace-acceptance/`；SDK原始結果存於 `experiments/evaluator-optimizer-v1/runs/workspace-<Run ID>/`。

## 離線證據與待確認

本輪新增版本選擇、版本dedup、精確快照限制、獨立3次預算、Prompt Hash檢查及Chrome驗收分支。原Schema、Gate、政策、Gold、RAG、Gemini生成與資料庫Schema均未改。

準備階段原本尚未執行真實API；現已完成並保存結果，且已離線核對修稿與政策。首次真人操作及企業全範圍可靠性仍未驗收。不能只以6分或Gate PASS判定可靠。
