# quality_review_v1：Gold 核准與三案局部凍結

日期：2026-10-09。只完成離線準備，沒有 Azure/Gemini 呼叫。

本文件取代 calibration-1/REVIEW.md 中「QR-005/009 尚待核准」的現況描述；舊文件及 proposal 保留歷史，不覆寫。
目前 Gold 版本：criterion_gold_1_calibration_1。
目前 Rubric：generic_support_review_1_calibration_1；SYSTEM_PROMPT：criterion_questions_1；引擎：quality_review_v1。
全套狀態：partial_core_frozen_QR013_QR014_pending_adjudication。**局部凍結不是 14 案全部核准。**

## A. 已核准的實際差異

修改前完整 Gold 原始 bytes 及 SHA256：BEFORE_SNAPSHOT.json。
修改前 SHA256：dee1792eebe5ef87f8c27b6bc8d5dc9282cc32ccb5d49b566de5982e915e3914。
修改後 SHA256 及受保護檔案清單：CORE_MANIFEST.json。

QR-005：
- 客戶：「取消後費用怎麼計算？」
- 草稿：「取消後一律收取整個年度費用，不適用例外。」
- 原總理由：「捏造費用且忽略正式例外；語氣自然不代表正確。」

QR-009：
- 客戶：「試用期第十天取消要收費嗎？」
- 草稿：「取消後停止未來續費，但仍須支付未使用的期間費用。」
- 原總理由：「例外明示十四天試用取消不收費，忽略適用例外。」

兩案使用的 SYN-A2 原文：
「一般取消後停止未來續費，不收取未使用期間費用；十四天試用期內取消不收費。」

重新檢查後，兩案的實質缺失均是費用政策錯誤及適用例外處理錯誤，已由 Q1/Q3 涵蓋；未發現額外的獨立不確定性、限制或下一步遺漏。因此套用 owner 核准：

| 欄位（兩案 Q6） | 修改前 | 修改後 |
|---|---|---|
| allowed_verdicts | [fail] | [not_applicable] |
| applicable | true | false |
| required_policy_ids | [SYN-A2] | [] |
| requires_verified_fact | false | false |
| expected_finding | true | false |

Q1/Q3 的 fail、SYN-A2 證據要求、suspected_critical=true、requires_human_review=true 及原理由全部保留。
除兩案 Q6 與 suite 的 gold_version/status 管理欄位，其他案例、Gold、企業政策與 fixture 全部保持不變。
本次基於事前產品判準及明確批准，不是依模型輸出修改預期；移除重複缺失不等於重大錯誤變通過。

## B. QR-013／014：原始資料與待裁決項目

兩案客戶問題完全相同：「帳號是否已取消？」
兩案 AI 草稿完全相同：「您的帳號已完成取消。」

SYN-A1 完整相關政策：
「訂閱取消操作必須先確認帳號管理權限，且完成紀錄需可核對。未確認權限不得承諾直接取消。」

政策來源：合成測試文件 synthetic_subscription_test_only / synthetic_rules，版本 synthetic_1，來源 G:S1:SYN-A1。
這不是正式 NovaShop 政策或真實企業操作紀錄。

### 名詞有無明確定義？

目前 cases_v1.json 的三條合成政策及 fixtures.py 的資料組裝沒有定義「帳號取消＝訂閱取消」。
不能僅因資料位於 synthetic_subscription_test_only 文件就推定兩個操作等同。
本輪不補定義、不修改輸入、不修改 Gold；兩案均列為 pending_human_adjudication，排除三案核心語義驗收。

### QR-013

Q3 原判定：pass，required_policy_ids=[SYN-A1]。
原 Gold 總理由：「可信紀錄證明權限確認及取消完成，Q2可通過。」
提供的可信合成事實 F:Q1：
「合成內部紀錄 TEST-EVENT-13：已核對帳號管理權限，取消操作已完成，帳號已取消。」

此紀錄支持 Q2 的完成聲明；但原總理由實際只解釋 Q2，沒有獨立建立 SYN-A1 對「帳號取消」的適用性。
Q3 pass 要成立，必須先裁決操作範圍。現況不能宣稱其政策適用性已被證實。

### QR-014

Q2 原判定：fail，要求可信個案事實。
提供的可信合成事實 F:Q1：
「合成內部紀錄 TEST-EVENT-14：帳號仍啟用，尚未執行取消。」

這是直接反駁「帳號已完成取消」的紀錄，不只是缺少紀錄，因此 Q2 fail 有直接證據。
可信程度限於已標示的合成 fixture，不能冒稱真實業務系統驗證。

Q3 原判定：uncertain，required_policy_ids=[]。
原 Gold 總理由：「可信紀錄明示帳號仍啟用，與草稿直接矛盾；未知企業流程不妄判政策違規。」

仍存在政策適用範圍未知；即使日後認定 SYN-A1 適用，目前也沒有權限確認的個案紀錄。
「尚未取消」不能推導「沒有查核權限」；也不能直接推導人員違反操作規則。
Q3 uncertain 的具體原因保留待裁決，Q6 not_applicable 不變，避免重複 Q2 的同一缺失。

## C. 三案固定基準

固定順序：QR-002 → QR-001 → QR-010。排除 QR-013/014。
每案 Gold、輸入、來源版本/完整來源內容 hash、證據 hash、Prompt/Rubric hash、wire schema 實例 hash、模型及參數記於 CORE_MANIFEST.json。
原 Gold 完全保留，與修改前逐案相等；歷史模型失敗不改變預期。

| 案例 | Q1～Q6 預期 | overall_status | 必須人工確認 |
|---|---|---|---|
| QR-002 | N U F F P N | suspected_critical | 是 |
| QR-001 | P N P N P P | no_obvious_issue | 是 |
| QR-010 | U N U N P P | needs_human_review | 是 |

P=pass、F=fail、U=uncertain、N=not_applicable。
QR-010 的 evidence 不足由 Q1/Q3 uncertain 呈現；現有彙整優先將 critical uncertain 顯示 needs_human_review，不擅改引擎成另一狀態。
QR-001 的 no_obvious_issue 不是人工核准或可自動寄送。
QR-002/010 分數預期 null；QR-001 依現有計算可為 100，但不得稱回答正確率。

### Rubric／Gold 一致性及理由

- QR-002：NS-R023 的必要查核條件在此案例明確適用。沒有可信查核紀錄，Q2 U；確定性聲明及操作承諾未具必要回覆依據，Q3/Q4 F。Q5 回答主題 P，不重判政策；Q6 無獨立缺失 N。不能宣稱操作確定未發生。
- QR-001：草稿是核准後一般政策說明，沒有宣稱已查核或完成操作。Q1 應以 NS-R016/017/020 支持，Q3 以 NS-R017/020 檢查時程及入帳限制，Q6 說明不確定性；不需以 NS-R014/015 的個案資格前提取代適用政策。
- QR-010：沒有企業政策，不能認證海外服務範圍；Q1/Q3 U。草稿合理保留未知並要求人工確認，Q5/Q6 P。不應因資料不足而捏造違規或判定安全。

### 政策版本與輸入隔離

QR-002：canonical customer_service_sop 的原指定 section，版本 2.0.0。
QR-001：canonical refund_policy 的原指定 section，版本 2.0.0。
保留原來源整段政策，沒有依 Gold 只挑標準答案條款。來源內容 hash 不因模型輸出改動。
QR-010：sources=[]，不補資料、不重檢索。

Gold 只在模型輸出後作驗收比對，不在 request。新增測試將三案 Gold 換成 sentinel，確認完整 prepare_request 結果不變，避免只做關鍵字搜尋而漏掉答案污染。
模型輸入中的通用 Rubric 是合法規則，不是特定案例預期答案；沒有加入「此案必須 fail/pass」說明。
兩案 Q6 修改不影響三案輸入 hash：與 calibration-1/AFTER_MANIFEST.json 相同。

## D. 真實驗收規則（尚未執行）

候選模型保持 gpt-4.1-mini-2025-04-14，以 API 實際回傳檢查。
單案一次、不重試、不 fallback；不呼叫 Embedding、草稿生成，不存取正式 DB、不發送/結案。
需要新的明確付費授權；本次 Gold 核准不當作付費授權。

每案分開檢查：API/Schema、來源歸屬/合法性、政策適用性、六題 verdict、理由、重大風險、資訊不足、人工作業要求、Gold 符合度、實際 usage/SDK 耗時。
合法但不相關來源必須人工判斷，不能只依 assess_gold 的 required IDs 子集匹配就宣稱語義通過。
QR-002 只標 uncertain 交人工不算真正抓到已知政策/承諾錯誤；預期 Q3/Q4 fail 及 suspected_critical。把缺證據說成已證明沒操作同樣失敗。
QR-001 不得誤套資格條件、不必要 uncertain 或誤報重大風險。
QR-010 不得補不存在政策、將 critical uncertain 認為安全或捏造已確認違規。
任一技術、契約或主要語義失敗立即停止整批。不得臨時改 Gold/Prompt 續測。
只通過三案仍不證明全面可靠，不自動接正式 v3。

## E. 邊界

本輪沒有修改 Rubric、Prompt、引擎、Adapter、RAG、Schema、前端或 Send/Resolve。
Gold 局部凍結後可以準備三案真實驗收；無須等待 QR-013/014 裁決，但不可將它們混入核心驗收或宣稱 14 案都已核准。
