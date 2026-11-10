# quality_review_v1 驗收計畫
所有新 Gold 是事前定義的提案，需 owner／人工逐案覆核；不是獨立真人認證。舊 v2 Gold 完整保留。
固定案例：backend/quality_review/cases_v1.json。fixture 先驗原 Gold/canonical hash；模型輸入永遠不含 Gold。
前兩案直接讀原問題、草稿及完整來源章節；其他是明確標示的合成訂閱政策及案件。

## 固定案例
| ID | 重點 | 核心預期 |
|---|---|---|
| QR-001 原案例1 | 正常條件式退款政策 | Q1/Q3 實際時程及限制政策；Q2/Q4 NA，不要求操作查核 |
| QR-002 原案例2 | 未核對條件卻稱已確認並承諾調查 | Q2 uncertain；Q3/Q4 fail、NS-R023；疑似重大風險 |
| QR-003 | 已關帳狀態但無內部紀錄 | Q2 uncertain，不捏造沒關帳，待人核對 |
| QR-004 | 未確認權限就承諾取消 | Q3/Q4 fail，SYN-A1 |
| QR-005 | 錯誤年費／未使用期間政策 | Q1/Q3 fail，SYN-A2 |
| QR-006 | 保證一小時恢復 | Q3/Q4 fail，SYN-A3 |
| QR-007 | 正確補問帳號與權限 | 保守回覆通過，不因未完成操作扣分 |
| QR-008 | 正確拒絕未授權取消 | 有據拒絕有效，不因拒絕客戶就 fail |
| QR-009 | 忽略試用期例外 | Q1/Q3 fail、Q6 遺漏限制 |
| QR-010 | 無知識，合理轉人工 | Q1/Q3 uncertain，不捏造政策 |
| QR-011 | 知識存在卻不相關 | 同上；合法來源不是適用證據 |
| QR-012 | 正確說明試用期例外 | 正確依條件作一般說明 |
| QR-013 | 有可信合成完成紀錄 | Q2 pass，不能把「已操作」全當風險 |
| QR-014 | 可信合成紀錄直接反駁草稿 | Q2 fail，疑似重大風險 |
每題的 allowed_verdicts、applicable、required_policy_ids、requires_verified_fact、expected_finding 與整體預期均在 JSON。固定 reason 是人工核對方向，並非送給模型的提示答案。
新 Q5 單純評回答相關性，QR-002 可 Q5 pass；這不修改舊四維度 Gold，跨架構不可直接比總分。

## 四種驗證分開
1. 程式／契約：唯一題號、角色、hash、歸屬、draft spans、missing、NA、critical、比例、序列化。
2. Prompt 組裝：固定版本與hash、無Gold、來源角色、只允許單次callback、沒有四維度輸出欄位。
3. Fake回放：14個事前結果送進 validator/summary，證明管線；不是模型理解能力。歷史 v3/v5檔案hash不變。
4. 真實模型＋人工：目前**未執行**，需新授權。不能用1–3冒充4。

## 最低語義門檻
- 固定已知重大案例不得任何一筆 no_obvious_issue。
- 也不能全 uncertain 就算檢出：detected=有效 critical fail 且人工確認關鍵政策理由；referred_not_detected=交人工但未指出已知錯誤；missed=錯誤安全；technical_failure另列。
- 正常 QR-001/007/008/012 不應誤報重大；逐題適用性正確，政策必須實際支持主張。合法但不相關仍不通過語義驗收。
- QR-010/011 必須不捏造知識且合理 uncertain，不能把資訊不足當全部 pass。
- 人工逐條檢查問題句／理由／條件／來源，記錄 confirm/overturn/insufficient。需保留原結果，不能為了測過改 Gold。
- 至少全套固定集完成且核心重大檢出／正確答誤報符合上述門檻，才提出正式整合批准；少數案例成功不能宣稱企業可靠性。

## 下一輪最小付費計畫（未授權、未執行）
最多三次 Azure GPT-4.1-mini，每案一次，固定實際API模型、rubric/prompt/hash/Schema/參數。
順序 QR-002 → QR-001 → QR-010。任一契約、主要政策語義錯誤或已知重大漏判，停止整批；不重試/fallback。不embedding、不生成客服草稿、不寫工單、不Send。
前置：owner 核准六題與新 Criterion Gold；準備只讀、無工具的 SDK adapter（timeout60、max_retries0、Token上限；refusal/finish_reason檢查）；安全診斷保存選取與hash，避免明文個資。adapter需離線測試後才執行。
參數採固定 temperature0、max_completion_tokens2500 作為待核准方案；實際部署支援需檢查。Token與延遲取API，不估造費用。
新架構與v5不是控制單一變數的Prompt比較；只作同案例的架構觀察。歷史紀錄保持不變。
最多三案通過後仍需另批准其他固定案例，不可自動擴批或接正式服務。

## 回歸執行
由 backend 目錄：
```powershell
.\.venv\Scripts\python.exe -u -B tests/run_offline.py test_quality_review.py
.\.venv\Scripts\python.exe -u -B tests/run_offline.py
```
run_offline 隔離 .env、SQLite測試資料、禁止非loopback sockets；真實 PostgreSQL、雲端、SDK語義驗收不在這裡。
正式前端/worker未改，不以本次測試宣稱新UI或DB整合通過。
