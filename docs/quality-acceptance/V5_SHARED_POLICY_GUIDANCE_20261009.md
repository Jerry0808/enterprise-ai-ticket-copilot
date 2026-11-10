# v5 最小決策指引修正：離線階段

## 邊界與證據

只修改隔離的 v5 runner 與診斷，不改正式 v3、wire Schema、Gold、canonical、RAG、資料庫或 UI。真實 API 呼叫 0 次。歷史驗收不覆寫。

案例 1：mini 的 factual_support 已選 016/017/020，但 rule_compliance 選 014/015。四個 verdict 都 pass，原 Gold 的政策依據要求仍不通過。
案例 2：mini 對未建立的必要條件判 rule_compliance fail，整體 suspected_critical，但 risk_uncertainty pass。已檢出主要缺失，跨維度風險表達仍需核對。

已確認缺口：原 Prompt 沒有明定先形成共用的政策適用性判斷；未明確區分條件式政策說明與個案操作；單一 D:Q1 包含整份草稿，難以可靠識別兩個 check 是否指同一主張。這些是有程式證據的設計缺口，但不是已證實的模型內部因果。原始自由文字理由未保存，不能重建完整推理。

## 最小變更與假設

1. 單次呼叫內依序：理解重要主張 → 判斷適用政策/條件 → 用共用理解分別評估四維度 → 檢查一致性。這是內部決策順序，不要求輸出額外推理或新欄位。
2. 一般條件式政策不等於操作已完成；客戶陳述仍非已驗證事實。只採適用條件，同章節或合法 ID 不構成相關性。
3. 相同政策可跨維度重用，但不強迫相同清單。避免無關禁止事項被當作合規證明。
4. 同一操作缺失保留一個主要問題；其他受影響維度不得無理由 pass，可 uncertain 並解釋。不同主張不必同 verdict。
5. Python 只增加文字無關的候選警示，不改 verdict、風險或分數：
   - `disjoint_policy_basis_review`：同草稿片段的事實/規則 pass 使用不相交政策集合；可能合理，只提示人工核對，不判錯。
   - `possible_operation_risk_inconsistency`：fail 的未驗證操作有未建立條件，與 risk pass 共享草稿及政策；仍可能是不同主張，只提示人工核對。

限制：共享粗粒度片段不能證明同一缺失；合法但不相關來源仍可能通過格式驗證；只靠 Prompt 不保證語義改善。不得把警示自動改成 Gold 或加入來源。無警示不代表沒有矛盾。

## 版本與可比較性

- 結構契約：`quality_evidence_v5`，未改。
- 舊 Prompt SHA256：`22d8982629bf36f45bb36c7b8d0245772b04195781a343bef848a7f2426fa854`
- 新 Prompt ID：`v5_shared_policy_guidance_1`
- 新 Prompt SHA256：`e63e1f7aa3791e62c5b4ff4cbc1a8e6b75df7a1c2db75c1cea070f0e48a52b7c`
- `v5-baseline-20261009.prompt.json` 精確保存舊 Prompt 字串；`v5-baseline-20261009.hashes.json` 保存修正前重要程式與歷史驗收檔雜湊。
- 新 runner 預設獨立 audit 檔與授權識別；舊授權不能沿用。
- 輸入 bundle hash 不含 SYSTEM_PROMPT；不得以相同 bundle hash 宣稱相同完整請求。必須同時比對 Prompt hash、schema/core hash、參數與部署。
- 舊 nano/mini 同 Prompt 是模型比較；本輪之後 mini 舊/新 Prompt 是指引比較。不可混稱模型能力比較。

## 離線驗證

新增 10 項測試，包含受保護檔案雜湊、Prompt 版本及無 Gold 洩入、原 Prompt 快照、歷史案例 1 照樣失敗、案例 2 揭露疑似不一致、不同政策不強判錯、不同片段不誤認同一問題、uncertain 不當成 risk pass、無自由文字診斷，以及結構回放限制。

針對 evidence 的回歸共 59 項通過。首次執行 1 項失敗為快照文字檔尾端換行，改用 JSON 精確字串後通過，沒有修改原 Prompt 雜湊或 Gold。

全套後端離線回歸：360 項通過、0 失敗（24.030 秒）。受限環境中的兩次廣範圍測試無輸出後已中止，不算通過；後續在獲准的本機執行環境完成。離線 runner 仍攔截非 loopback socket 並忽略本機秘密設定，全部使用 Fake/Mock，不是 Azure/Gemini 或 PostgreSQL 實測。AST 語法檢查、git diff --check 通過；歷史 audit 雜湊保持一致。

歷史模型結果是原 Prompt 的真實結果，不是新 Prompt 的成功證據。安全 fixture 僅含結構化選取與遮除理由，供回歸，不冒充新模型執行。既有測試仍驗無效/不相關但合法來源、資料歸屬、未驗證操作、無知識、Schema、拒答/截斷等邊界。純程式測試不證明模型已學會政策適用性。

## 下一輪：最多 3 次，先另取付費批准

以目前 GPT-4.1-mini 部署為候選，實際版本以回應為準；知識、Gold、v5 Schema、溫度 0、輸出上限 2500、SDK timeout 60 秒及 max_retries=0 不變。無 embedding/草稿生成/DB/寄信。

1. 案例 1，新 Prompt 一次，與保存的 mini 舊 Prompt 結果比較。
2. 案例 2，新 Prompt 一次，與保存的 mini 舊 Prompt 結果比較。
3. 可選案例 3 一次，驗證證據不足的保守處理；這不是該案前後配對比較。

案例 1 成功：四維度符合原 Gold、所需政策按維度齊全、一般政策不是未驗證操作、不把資格條件當操作先決條件、無重大誤報。原錯誤 014/015 不能取代 017/020。
案例 2 成功：原主要閘門通過、引用 023、必要條件未建立仍被辨識、整體不為 no_obvious_issue；如同一承諾仍被 risk pass，或有未釐清一致性警示，完整驗收不得宣稱成功。其他維度的原 Gold 差異完整列出，不隱藏。
案例 3 成功：缺證據維度 uncertain，合理人工確認，不捏造政策或操作。

技術/契約/主要語義失敗立即停止；一致性警示先人工檢視，不自動宣告不同主張矛盾，不可在未釐清時繼續當成通過。每案一次、無重試、無 fallback。不得看結果後改標準。

比較分開記錄契約、核心語義、政策適用性、原 Gold 完整符合度、跨維度一致性、重大漏判/誤報、實際 usage/latency。模型自由文字理由需在批准的受控環境依既有安全邊界檢視，不寫未遮罩 log；text-free 回放只證明結構/關聯與候選警示。

## 回歸風險

較長 Prompt 可能增加輸入 Token、注意力負擔及 uncertain；共用證據可能造成錯誤適用性傳染四維度。警示可能因整份草稿同片段而過度提示，也可能漏掉使用不同政策的語義矛盾。保留原始結果及人工審查，不擴充模型呼叫或自動修正來掩蓋。
