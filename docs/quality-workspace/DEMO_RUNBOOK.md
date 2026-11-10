# 工作台品質整合：啟動、驗收與復原

## 先完成 PostgreSQL 驗收（零模型費用）

在專案根目錄 PowerShell 執行：

```powershell
.\backend\.venv\Scripts\python.exe -B .\scripts\verify-quality-workspace.py --prompt-db-password
```

在終端隱藏輸入目前 `rag_phase5` DB 密碼，不在聊天貼密碼。只回貼最後 JSON。此模式使用自有 18280／18273 連接埠、Chrome、真正 PostgreSQL，建立並保留一筆清楚標示的合成工單、人工回覆與模擬發送紀錄。**不呼叫 AI、不寄信、不刪資料、不停止現有 Demo、不遷移 Schema。** 會核對最終回覆、單筆模擬發送與知識 corpus Hash 未變。

前置：Docker／既有 PostgreSQL 可用、已安裝原專案 Python／Node／Chrome；18280、18273 不被占用。失敗時保留紀錄，不會假裝通過。此指令不帶 `--live`。

### TK-0046 既有合成工單續驗（不再新增）

第一次 PostgreSQL 驗收已建立 TK-0046，但在前端編譯完成後測試腳本被更新，發生版本提示斷言不一致。已固定瀏覽器腳本快照並保存版本 manifest；建置期間來源變更會停止，不會混用版本。

```powershell
.\backend\.venv\Scripts\python.exe -B .\scripts\verify-quality-workspace.py --prompt-db-password --resume-ticket 46
```

此模式先由 SQL 與 API 雙重核對工單主旨、問題、合成姓名／Email 與 open 狀態，僅續驗匹配案例。仍會人工填入已保存重播建議稿並模擬發送、結案一次，不是純唯讀；不重建工單、不執行模型。若已結案或不匹配則停止，不改寫該工單。驗收期間不要修改產品或測試程式。

## 展示啟動：預設重播，不花 Token

若原 Demo 已開，先按原方式正常停止，再啟動新模式：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\stop-demo.ps1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-demo.ps1 -Interactive -SupportDemo -QualityEvalDemo -ConsoleCredential
```

等 READY。已有不同模式時工具拒絕接管，不會自行重啟。新舊頁面需重新整理載入新版前端。

1. 開客服工作台，選一張測試工單。
2. 品質面板選「C002 合成日期保證測試（不屬於目前工單）」。
3. 保持「已保存真實執行紀錄重播（零 API 呼叫）」。
4. 按「AI 品質評估」，查看 0／2／0、FIXABLE、NS-R020 與具體原句。
5. 按「AI 優化草稿」，查看真正保存的 Optimizer 稿及 Re-Evaluator 2／2／2 PASS。
6. 按「採用建議草稿」，只改合成沙盒。不要把它當成當前客戶工單的評估或直接送給不相干客戶。

現場說明：「這是事前真實 Azure 執行紀錄的重播；Python 重新驗證契約，所有回覆仍由人決定。PASS 不是發送授權。」

## 即時模式：目前不建議作為唯一現場路徑

只有新的明確授權才使用 `-QualityEvalLive`。它不自動啟動任何模型，仍須人工按鈕，使用不可重設的四次共用預算帳本。本輪已用一次，結果 REVIEW；**不要為取得 FIXABLE 重跑同一案例**。API 精確快照去重會回傳已保存結果。

「目前工單回覆快照」只接受使用者已審查範圍及資料性質的合成退款工單。啟動前由私密環境設定 `QUALITY_EVAL_DEMO_SYNTHETIC_TICKET_IDS`（逗號分隔 ID）；沒有清單就拒絕傳送，不會根據姓名／Email 猜測資料是合成的。一般正式客戶資料不在本次授權範圍。

## 關閉新功能／回退

正常停止後，使用原命令，不加品質旗標：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-demo.ps1 -Interactive -SupportDemo -ConsoleCredential
```

使用原 `main:app`，不掛新 API、不載入新面板、不啟動品質背景工作。已保存品質檔案保留，既有工單與原始草稿不回滾。

## 中斷與復原

- 刷新：讀取保存紀錄；不重送付費請求。文字變更會標示舊評估過期。
- API／契約錯誤：顯示「評估未完成」，仍能人工編輯與原流程處理。
- 工作中重啟：紀錄標示未知結果，不能自動重試；先核對原 worker 與實驗 raw／usage。
- `active.lock` 若因異常退出殘留，**先確認沒有正在工作的品質程序，再由維護人員處理精確鎖目錄**；不要刪除任何 job、run、預算帳本或原始紀錄。
- 失去網路：使用明確標示的重播。不要把它宣稱為當下真實 AI。
- 本輪 live C002 是 REVIEW，沒有優化稿；請選重播模式看歷史成功鏈，而不是改判定或重試。

所有品質文件與 Token 紀錄僅限本機受控使用，不提交 Git 或對外公開原始敏感資料。
