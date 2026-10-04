# Correctness & Reliability Hardening

本輪只修正五個已確認問題，不推進 Document RAG、不新增資料表或套件。

## 收件進度

Gmail IMAP 仍使用 readonly + BODY.PEEK。由新到舊掃描 UNSEEN，
已持久化 provider_message_id 不占新案件額度；最多準備 limit 個新案件。
同步服務仍再次去重，資料庫 unique constraint 保留。
舊信不再被固定最新候選窗口阻塞。大量未讀／已匯入信仍可能增加掃描時間；
本輪未引入郵件游標或背景工作佇列。

## 回覆來源

結案及寄信請求新增可選 response_origin：manual / ai_direct / ai_edited。
資料表不變，仍保存 used_ai_suggestion / was_human_edited。

- 編輯器保存起始 AI 文字；人工先寫、清空重寫或明確標為純人工，不因晚到 AI 改變來源。
- 客服可在保留文字的情況下標記純人工。
- ai_direct 必須與目前 AI 草稿完全相同（忽略首尾空白），否則 422。
- ai_edited 代表客戶端紀錄／客服宣告從 AI 草稿編輯，不是語意採用率或內容有據性證明。
- 舊客戶端未提供來源時，僅完全相同的文字歸為直接使用，其餘保守歸為人工。
- 歷史記錄不回填，也不能追溯修正舊來源判斷。

## 已結案工單

一般 AI analysis / reply / workflow 對已結案工單回傳 409；不提供 reopen。
AI 結果保存使用帶 status 條件的原子 UPDATE，拒絕結案後的晚到結果。
知識關聯寫入只在短持久化交易取得列鎖，外部 AI 呼叫不持有列鎖。
不同未結案 AI 請求彼此的版本／排序問題不在本輪。

## 工單選取

搜尋／篩選只影響列表；目前選取工單由獨立狀態／路由管理。
即使列表零結果，編輯器不偷偷替換。明確切換仍使用原本離開警告，工作階段草稿保留。

## SMTP 結果

明確拒絕或尚未開始提交：503，detail.code=email_not_submitted，outcome=rejected。
提交途中失去 acknowledgment：503，email_submission_uncertain，outcome=uncertain。
SMTP 已接受但 DB 保存未確認：500，email_persistence_uncertain，outcome=accepted。
成功回應及既有 delivery evidence 仍只表示 SMTP accepted，不是 delivered。
以上錯誤訊息皆為固定安全文案，不包含供應商原文、憑證或郵件正文。

前端對不確定 API／網路結果暫停本次工作階段的重寄，保留回覆。
只有人工確認未寄出且無後端提交紀錄後才可明確解除；解除本身不會發送。
沒有自動 retry，沒有 durable SendAttempt。本機保護無法跨刷新、分頁或後端重啟，
API 也沒有持久不確定狀態可阻止其他客戶端重寄；必須人工核對寄件匣和 DB。
不宣稱 exactly-once。

## 回歸驗證方式

Backend：在 backend 執行 `.venv\Scripts\python.exe -B -m unittest discover -s tests`。
勿從 backend 根目錄廣泛 discovery，舊 test_gemini.py 可能呼叫外部服務。
Frontend：`node --test tests/frontend/presentation.test.mjs`；
`node --test tests/frontend/hardening-interaction.test.mjs`。
互動測試使用已安裝 Chrome、實際 App 和攔截的合成 API，不使用真實後端。
另執行 lint、build、pip check、PII boundary dry-run 和 git diff --check。
SQLite 交錯工作階段測試不代表 PostgreSQL 真實並行整合已驗證。
