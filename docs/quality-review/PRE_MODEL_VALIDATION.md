# quality_review_v1 模型前準備：離線驗收結果
日期：2026-10-09。

## 結果
| 驗證 | 實際結果 |
|---|---|
| Adapter專項Fake SDK | 23/23 PASS，0 failures/errors |
| 最終完整後端離線回歸 | 420/420 PASS，0 failures/errors，23.853秒 |
| 原隔離引擎測試 | 包含於完整回歸，仍通過 |
| 原v3/v5與歷史基準 | 原baseline hash測試通過 |
| PRE_MODEL_MANIFEST受保護7個檔案 | 重核0差異；Rubric／新Gold／舊Gold／canonical保持不變 |
| git diff --check | exit0 PASS；只有原工作目錄LF/CRLF提示 |
| 本輪新增Adapter／測試／PRE_MODEL文件尾空白掃描 | 無匹配 |
| 本輪新增範圍常見Key／含密碼DB URL模式掃描 | 無匹配；不是完整安全認證 |
| 真實Azure／Gemini／Embedding | 0次 |
| 正式DB／前端／雲端／Email | 未修改、未操作 |

## 覆蓋範圍
合法六題輸出、三案預定Fake資料、實際回應model及usage映射、usage缺失null、逾時、401/429/503、
拒答、截斷、content_filter、非stop、非法JSON／Schema、跨input hash、非法來源、客戶陳述冒充可信事實、
合法但不相關政策仍需語義核對、安全診斷、無raw SDK exception context、單次／並行不重複請求、
環境缺設定前置拒絕、close失敗不掩蓋成功、負Token拒絕。

Fake通過不能證明GPT-4.1-mini的語義判定，也未證明雲端部署會接受實際wire Schema。
Adapter呼叫使用已有AzureOpenAI SDK，無新增套件，未載入真實.env。所有測試mock SDK並封鎖socket。

## 本輪實際修改
- 新增 backend/services/quality_review_adapter.py。
- 新增 backend/tests/test_quality_review_adapter.py。
- 修改 backend/services/quality_review_contracts.py：僅安全例外類別ReviewProviderError，模型輸出Schema不變。
- 修改 backend/services/quality_review_service.py：僅安全傳輸／契約錯誤碼與已取得usage的保存；Prompt、判準、彙整不變。
- 新增 PRE_MODEL_CONSISTENCY_REVIEW.md、PRE_MODEL_ACCEPTANCE_PLAN.md、PRE_MODEL_MANIFEST.json及本報告。

## 放行決策
技術Adapter離線準備已完成；**不具備直接執行付費語義驗收的全部條件**。
需要owner先核准QR-002 fail/uncertain判準及Q6/Q2排重邊界，並決定QR-003/014需如何修正文義或Gold；
之後再批准最多3次、每案1次、失敗停批不重試的付費範圍。未改任何Gold來提高通過率。
更不能接入正式v3；需要另行語義驗收與整合批准。

本輪完成後停止。無commit／push／deploy，保留原有未提交變更。
