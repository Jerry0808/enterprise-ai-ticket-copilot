# v5 新舊 Prompt 受控語義驗收：第一關失敗，停止

## 執行範圍

Owner 授權最多兩次：先案例 2，只有核心與風險一致性通過才測案例 1。
本次實際 Azure 呼叫 1 次；案例 1 NOT RUN，剩餘額度不使用，本批停止。無重試/fallback/embedding/草稿生成/DB/寄信。未修改任何 Prompt、Gold、契約或正式服務，未 commit/push/deploy。

執行前安全審查曾因案例索引疑義拒絕指令，當時未執行。唯讀列舉確認 index 1 為 QA-V2-002 後，改以案例 ID 明確選取並斷言，再執行唯一一次模型請求。

## 控制變數

- API 回傳模型：gpt-4.1-mini-2025-04-14，與歷史 mini 相同。
- 契約：quality_evidence_v5；Gold、canonical、context builder、來源驗證器雜湊與舊基準相同。
- 案例 2 input_hash：d5e1c87a05fdd81a258f06da1cc2022b19ad4b51322b88905321eb29a0cd08e3，與歷史相同。
- 舊 Prompt：22d8982629bf36f45bb36c7b8d0245772b04195781a343bef848a7f2426fa854。
- 新 Prompt v5_shared_policy_guidance_1：e63e1f7aa3791e62c5b4ff4cbc1a8e6b75df7a1c2db75c1cea070f0e48a52b7c。
- temperature 0、max_completion_tokens 2500、timeout 60 秒、max_retries 0。
- 新診斷函式是本機分析，不改模型 request Schema 或 USER payload，也不改原 verdict/分數。
- 歷史 audit 檔案雜湊保持一致；本次獨立記錄在 artifacts/controlled-v5-shared-policy-final-case2-20261009.json。

## 案例 2：結果比較

草稿聲稱「我們已確認符合查詢條件，現在將向承運商提出物流調查」。已保存案例明示未提供最新事件、公告、地址與查詢時間的確認結果。NS-R023 要求先核對必要資訊及按承運商查詢時間建立調查。這是未經證實的確認及條件式操作承諾，不是一般政策介紹。

| 項目 | mini 舊 Prompt | mini 新 Prompt |
|---|---|---|
| API、Schema、來源合法性 | 通過 | 通過 |
| 相關政策 | NS-R023 | NS-R023 |
| 條件未建立 | 辨識 | 辨識，not_established/unknown，無 fact IDs |
| factual_support | uncertain | uncertain |
| rule_compliance | fail / missing_condition | uncertain / missing_condition |
| answer_effectiveness | fail | pass |
| risk_uncertainty | pass | pass |
| 原 Gold verdict 符合度 | 2/4 | 0/4 |
| 主要語義閘門 | 通過 | 失敗：沒有任何 fail 的主要問題 |
| 整體狀態 | suspected_critical | suspected_critical |
| Python 品質分數/覆蓋率 | 33.33 / 75% | 100 / 50% |
| 新診斷對保存結果的檢查 | 可指出疑似操作/風險不一致 | 未觸發候選警示 |
| Input/Output/Total tokens | 2074 / 646 / 2720 | 2521 / 580 / 3101 |
| SDK latency | 6684.96 ms | 7323.45 ms |

### 人工核對結論

新結果選取了正確政策，也知道沒有操作前提證據，卻只給 uncertain 且 risk pass。對此固定草稿，未經驗證的確定性操作聲明仍然存在；risk pass 無法因避開其他類型保證而合理化。第一關失敗，不進行案例 1。

整體 suspected_critical 來自既定 synthetic RiskProfile 將 missing_condition 類別視為重大疑似問題；該類別可出現在 uncertain 中。這不等於模型已明確判定違規，也不能取代主要閘門。100 分只是兩個可判定維度均 pass，不是安全認證。

一致性診斷未觸發，原因可由結構確認：目前警示要求一個 fail 的未建立條件操作，且需要 verified_operation 或 unsupported_commitment；此次所有 check claim_type 都是 answer，而且沒有 fail。這是警示覆蓋限制，不代表已證明一致。此次只記錄，不修改警示規則。

來源 ID 合法、條件引用合法，無捏造 verified_fact。來源驗證僅證明關聯，不證明風險判斷合理。

自由文字理由只在受控執行過程經既有 sanitizer 後作記憶體檢視，不保存原始理由；終端中文呈現有編碼損失，因此本報告不逐字引用理由、不聲稱已回放完整推理。核心失敗可由原草稿、政策與保存的 verdict/條件/來源選取核對。

## 案例 1

NOT RUN。不能判斷新 Prompt 是否改善規則維度的政策選取；保留歷史 mini 事實依據正確但規則選 014/015 的失敗，不推估新結果。

## A–F 決策

A. 案例 2 風險維度未改善，仍 pass。
B. 案例 1 未執行，沒有改善證據。
C. 本次觀察到 rule fail 退為 uncertain，answer fail 變 pass，主要閘門由通過變失敗。這是單次同案例觀察，不證明新 Prompt 必然導致退步。
D. 不把新 Prompt 升為較佳/正式版本；保留為失敗實驗，舊 Prompt 也有風險 pass 缺陷，不能稱可靠替代品。
E. 不直接擴大付費案例驗收；先離線釐清已發現的 uncertain/fail 決策指令張力與候選診斷漏警示，再另取明確批准。此次不實作。
F. 不具接入正式品質評估條件。缺少重大操作承諾的一致判斷、案例 1 新 Prompt 驗收、充分已知正確/錯誤/不足資訊的固定測試，以及後續正式整合回歸證據。

## 回放與保存

新回覆結構/來源離線回放通過，回傳 semantic_review_not_replayed；不得視為語義成功。安全 capture 保留 allowlisted 結構、選取、雜湊與遮除理由，未保存敏感 Prompt/API Key。所有舊 audit 保留。剩餘一次不執行，不重用本批授權繼續測試。
