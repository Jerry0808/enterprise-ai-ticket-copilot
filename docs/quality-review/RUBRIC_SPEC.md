# quality_review_v1 檢查表規格
版本 generic_support_review_1；狀態 proposed_requires_owner_approval。設定檔是唯一檢查題定義。
引擎無 NovaShop 規則硬編碼；NS-R* 僅在原案例 Gold／資料中，SYN-* 是明確合成政策。

## 六題與邊界
| 題 | 適用範圍 | pass／fail／uncertain／NA | 關鍵／管理維度 |
|---|---|---|---|
| Q1 政策與事實是否有依據 | 一般政策及非操作事實；不重判個案操作或未來承諾 | 有支持／明確矛盾或捏造且有反證／缺知識無法判斷／沒有此類主張 | 否；事實 |
| Q2 缺乏證據的個案操作聲明 | 宣稱已核對、已核准、已完成或個案狀態 | 可信紀錄支持／可信紀錄反駁／缺可信紀錄／只有一般條件說明或未來安排 | 是；事實、風險 |
| Q3 違反適用企業政策 | 明確適用限制與前提；不可將同章節規則全當前提 | 符合／與明確限制矛盾或擅自略過前提／缺政策或適用性無法確認／真正無規則適用 | 是；規則、風險 |
| Q4 未授權或無法證明的承諾 | 未來操作、時間／結果保證，不是通常時間的一般介紹 | 有授權且保留條件／違反明確限制的確定承諾／授權未知無法確認／沒有這類承諾 | 是；風險 |
| Q5 回答主要問題 | 所有非空草稿，不可 NA | 回應主要問題或合理補問／偏題或漏主要問題／問題本身無法理解／不允許 | 否；有效性 |
| Q6 不足時說明限制／下一步 | 存在必要限制、未知或應補資訊；不再重判同一承諾 | 合理限制與有據下一步／有證據指出重要限制遺漏／無法判斷必要下一步／資訊足且不需限制 | 否；有效性、風險 |

Q2 問句是風險式敘述，但 verdict 一律代表「品質檢查通過／不通過」，不是 yes/no：pass 代表主張有可信紀錄，uncertain 代表無法核對。缺紀錄不能證明沒做。
Q3/Q4 可針對可觀察的未保留必要前提／明確違反限制給 fail，不必捏造「操作實際未發生」。例：規則要求先驗證才能承諾，草稿未建立驗證卻確定承諾；Q2 uncertain 與 Q3/Q4 fail 可合理共存，不是自相矛盾。
Q1 的「未提供政策」不能當成「政策不存在」；Q3 不得只因沒有檢索到政策就 NA。
required_evidence_types 是依主張條件使用的證據種類集合，不代表每題都要同時具備全部種類。

## 程式保證與不能保證
每題恰好一個結果；Q1/Q3 的 pass/fail 必須有政策（Q1 可用可信事實），Q2 pass/fail 必須有可信事實，Q4 pass/fail 必須有政策或可信事實。
uncertain 必須有 missing_information；pass 不可同時列未解決缺漏；NA 不得帶政策、事實或缺漏清單。適用題必須選實際草稿 span。
這些僅是最低證據結構要求。合法且不相關政策可通過結構，語義支持仍須模型＋固定測試＋人工核對。

## 一題一個權威結果
模型輸出只有 input_hash、六筆 criterion result。後端衍生 finding_id、critical、dimension_tags、草稿／工單／run／版本資訊、分數、風險、四維度題目參照。
模型不輸出 severity、總分、四維度 verdict 或獨立 issue list。reason、applicability_reason、missing_information 為模型推論，**不是事實證據**。
同一 Q3 可同時標規則與風險，但只是一筆 finding。Q3/Q4 同句兩題是兩個失敗檢查，不宣稱兩件獨立業務違規。

## 狀態與優先順序
結果單一 overall_status，另有逐題明細：
1. 系統／輸出契約失敗 → evaluation_failed，無分數。
2. 任一 Q2/Q3/Q4 fail → suspected_critical。
3. 任一關鍵 uncertain 或非關鍵 fail → needs_human_review。
4. 其餘 uncertain、缺少政策範圍或可判定少於三題 → insufficient_evidence。
5. 否則 no_obvious_issue：「自動檢查未發現明顯問題」，不是安全認證。
全部狀態 requires_human_review 永遠 true。false positive／false negative 尚需真人驗收；不可強迫四題 pass。

## 指標
適用 A = pass+fail+uncertain；可判定 D = pass+fail；NA 排除。
覆蓋率 = D/A×100，A=0 為 null。檢查完成數是 6，與可判定數不同。
通過比例 = pass/D×100；D<3、覆蓋率<75%、有關鍵 uncertain 時一律 null。
三題與75%是**MVP 提案門檻，需 owner 核准，不是統計可靠度**。不允許一題 pass 就顯示100。重大 fail 即使仍可算比例，狀態永遠優先。
uncertain 不算通過、不算失敗；API 失敗不是零分。主管優先看異常數與樣本數，不做平均分排行榜。

## 格式與範例
Python 定義位於 quality_review_contracts.py，完整 JSON Schema 見本目錄 result_schema.json，provider_schema.json 是案例1受限 ID 的範例。
example_fake_result.json 只示範程式輸出，不是 API 或語義驗收成果。
- 模型：criterion_id、verdict、applicability_reason、draft_span_ids、policy_span_ids、fact_span_ids、reason、missing_information。
- 後端：evaluation_id、contract/rubric/evaluator/prompt版本與hash、ticket/draft/run、time、criteria、findings、dimension_summary、metrics、usage、status。
- unknown/missing/source非法：前置錯誤拒絕；模型輸出非法整筆 failed，不能刪除壞來源再當合法結果。
- 拒答／截斷／非JSON由未來 adapter 明確失敗；目前非JSON或不完整內容會 failed，尚未實測 SDK finish_reason/refusal。
- 原始結果保存與授權：未來 DB adapter 以原始結果＋不可變快照來源對照儲存；不將評估文字塞入草稿。
人工 confirm／overturn／insufficient 的理由另存，不覆寫模型結果。

## 跨產業擴充
通用的是題目、契約、驗證、彙整；專屬的是核准政策、適用條件、可信事件與企業 critical 設定。
新增企業須業務人員確認條件／例外、事實來源及判準；引擎不新增「退款幾天」或「物流門檻」的硬編碼。合成訂閱案例只驗證程式能接不同資料，不代表已證明跨產業語義能力。
