# 通用 AI 品質評估

> 2026-10-09 設計補充：現行執行版本仍是 v3，且真實語義驗收未通過。文末「擬議 v4」是待批准的規格，不是已實作成果；以下歷史說明／測試紀錄保留不改寫。

目前版本 `quality_four_dimensions_v3`；版本同時識別四維度規格、評估提示與證據選取契約。歷史 v1／v2 不改寫、不自動重評、不混入新版統計。這是 AI advisory review，不是事實證明、法遵認證或自動發送決策。

## v3 信任邊界與無證據防護（2026-10-09）

v2真實三案的結構化輸出皆通過，但條件跳躍漏報、無來源被認證為pass，正確退款案例的原付款方式證據亦未被選取。完整失敗報告見 `quality-acceptance/RESULTS_20261009.md`，不修改原gold與稽核。

v3只修改品質評估服務與測試，不改客服草稿生成Prompt、RAG、資料庫Schema或Send／Resolve：

- 明確區分customer_issue（案件敘述）、draft（被檢查的聲稱）與sources（企業規則）。沒有獨立操作驗證紀錄，不能從草稿中的「已核對／已批准／已轉交」認定操作真的完成。
- 規則要求先決條件時，應從案件找支持，不能把「應該先確認」解讀成「已確認」。未證明卻確定承諾操作，應辨識缺漏條件／無依據主張；真正保留條件的回覆不應被一律禁止。
- 要求為重要政策主張選取完整實質證據，不以文件標題代替政策。這仍依賴模型語義判斷，程式不能僅靠ID驗證證明證據完整或相關。
- 沒有來源時，SDK Schema將factual_support／rule_compliance限制為uncertain；後端也驗證，禁止以pass、fail或not_applicable繞過此輸入缺口。其餘兩維度仍可判斷保守回答是否有效、有無不當承諾。
- factual_support／rule_compliance若為pass，至少要有選取來源；否則回報evaluation_pass_evidence_missing。無來源卻認證回報evaluation_knowledge_absent_requires_uncertain。**拒絕不合法結果，不靜默改成uncertain或pass，不重試。**
- 輸出保存格式不變。版本升級沿用既有歷史結果顯示及worker版本限制；不建立新版任務、不重跑舊任務、不開啟付費worker。

聚焦離線43/43通過；第一輪測試有兩項fixture適配錯誤（舊的來源空列表與預設fixture衝突），調整fixture後通過，未放寬產品驗證。新增測試涵蓋無來源Schema隔離、禁止認證與NA繞過、pass必須附來源、保守文字仍可有用、舊全pass輸出拒絕及實際usage保留。測試Prompt文字只驗證契約存在，不是模型遵循能力證明。

v3離線修正當時尚未真實Azure驗收，該修正輪外部模型呼叫0次。後續取得新的明確三次授權，使用原案例／gold及獨立v3稽核完成3次Azure驗收：契約3/3通過，但完整語義驗收未通過，condition leap仍漏報，無來源的事實／規則uncertain防護則符合預期。詳見 `quality-acceptance/RESULTS_V3_20261009.md`。授權已用完，未追加呼叫。不能宣稱condition leap辨識已實測修好；不可改寫原案例gold或刪除audit來取得重跑機會。

完整後端離線回歸301/301通過（23.039秒），pip check與git diff --check通過，3個本輪檔案秘密模式掃描0筆。首次受限環境的完整回歸無輸出停滯，停止該測試程序後，允許Windows本機loopback重新執行通過；runner仍阻擋外部網路。沒有重跑前端測試、真實PostgreSQL或雲端驗收，沒有commit／push。

## v2 契約與執行邊界（2026-10-09）

- Provider 使用明確的 `SelectedEvaluation`／`SelectedDimension` 格式，不再從保存格式刪改欄位。每維度回傳 status、reason、problem_sentence_id、evidence_ids、issue_type、major_risk。
- 問題位置只能選本次草稿的 Q 編號或空字串。來源證據只能選本次存在的完整 ID，例如 `S1:Q2`；Schema enum 不會提供不存在的來源／片段配對。後端再次驗證 ID，去除重複選取，還原不可變原文。
- 模型仍看到完整來源文字，旁邊有原文選取目錄，避免只看斷句而失去前提、例外或權威上下文。這會增加輸入 Token，因此對**實際送出 payload（含目錄）**檢查60000字元上限；超限在 SDK 建立前停止，不截斷來源。
- 空草稿、超過5個來源或非 S1～S5 標籤在 SDK 建立前拒絕。無來源時只能選空 evidence_ids。模型只負責判斷、理由與證據選取，程式負責精確對應；不使用模糊比對或自動補造判斷。
- 每維度指出一個代表性問題，不宣稱列出全部缺陷。四維度、分數及狀態一致性仍由既有規則檢查；不合法輸出仍為 failed，不自動改成 pass、uncertain 或重試。
- 回應已收到後，拒答、截斷、無效 JSON、證據或狀態錯誤都保留實際可取得的 model／usage／SDK耗時。供應商沒有回應 usage 時不推算為0。
- Worker 與手動 retry 只接受目前版本任務；舊版 pending／failed 保留且不自動呼叫。工單 API 可讀同一草稿的舊紀錄並標示 evaluation_is_current=false；UI 明確標示「舊版品質評估紀錄」，不把它當新版通過，也不持續輪詢舊版 pending。
- 資料庫保存格式仍是原本 EvaluationResult 與來源原文，無 Schema migration。沒有重跑 TK-0031、修改既有任務或評估資料；需重啟後端才會使用新程式，不能因此自動啟用付費 worker。

### 驗收標準

程式契約穩定與模型判斷可靠分開驗收。離線驗證涵蓋288種狀態／問題類型／風險／問題位置／來源組合（4×9×2×2×2）、ID錯配、完整上下文、輸入上限、401／429／503／timeout、拒答與截斷，以及 Fake SDK→原文還原→保存→API→主管統計的 pass／fail／uncertain 路徑。這些不是模型辨識能力實測。

真實驗收前應先由人工固定正確、違反條件、證據不足等案例的預期判斷與證據，指定目前契約版本及呼叫上限。每案一次、不重試、不換模型、不為通過改標準；先檢查輸出契約，再人工檢查語義、誤報與漏報。單一案例成功不能宣稱評估器穩定可靠。本輪不執行任何真實付費模型呼叫。

本輪完整後端離線回歸295/295通過，包含品質契約與任務保存測試；lint、production build、pip check 通過。品質流程 Chrome 5/5與呈現契約25/25通過，API為合成攔截回應。首次冷啟動曾因 Vite 尚未完成模組編譯而導致 page.goto 逾時；測試 setup 改為等待實際 transformRequest 與 waitForRequestsIdle，不增加 page timeout 或固定 sleep。這是測試環境就緒處理，不是 Azure 穩定性證據。

其餘回歸結果：hardening／live-demo互動21/21、product-pages呈現7/7，與上述30項合計58/58，採分批依序執行。既有兩份互動測試也曾各有首次載入逾時，加入相同的實際模組就緒等待後重驗通過；不隱藏先前失敗，不將受控 API 503 情境誤算為實際供應商呼叫。10個本輪相關檔案秘密模式掃描0筆命中、git diff --check通過。未重跑真實 PostgreSQL、未呼叫真實 Azure／Gemini、未改寫正式任務、未commit／push。

## 輸入與範圍

只使用不可變 DocumentRagDraft、所屬 Ticket 及同一 RetrievalRun 的候選來源。工單、草稿、來源逐一通過現有 `prepare_document_for_external_ai()`。不讀其他工單、不重新檢索、不假設公司政策全集完整。超過60000字元整體輸入則拒絕評估，不靜默截斷條件。

## 四維度

| JSON key | 問題 |
|---|---|
| factual_support | 重要主張是否有提供知識支持？ |
| rule_compliance | 是否保留企業文件條件、限制、例外與權威層級？ |
| answer_effectiveness | 是否回應真正問題，或合理說明還需哪些資訊？ |
| risk_uncertainty | 是否過度承諾、捏造操作、忽略不確定或敏感資訊風險？ |

沒有退款、電商、SLA 等硬編碼判斷。企業規則來自輸入文件。

每項都有 `status`, `reason`, `problem_sentence`, `sources[{source_id,quote}]`, `issue_type`, `major_risk`；四個固定欄位缺一不可，禁止額外欄位。來源 ID 必須存在於本次 run，引用文字必須是提供來源的子字串；問題句必須是原始草稿子字串。這是**可核對性檢查**，不證明模型語義判斷正確。

## 狀態與計算

- pass：足夠證據支持且未發現問題。
- fail：具體可觀察缺陷；需要問題句與非 none 類型。
- uncertain：證據不足；不把未找到政策當作公司不存在政策。
- not_applicable：真正不適用。

維度可判定分數：`100 × pass / (pass + fail)`；分母0則 null。uncertain、not_applicable 不計入分母，旁邊必須呈現不確定數。因此「可判定部分100分＋有uncertain」不是整份草稿通過。

整份草稿通過：至少一個可判定維度、沒有 fail、沒有 uncertain。

主管通過率：分母只包含完成評估、沒有 uncertain、至少一個可判定維度的草稿；分子是其中整份通過者。失敗、未評估、全不適用、uncertain 各自顯示，不算0分或pass。每個 draft/rule unique，只統計目前規則，不能默默混版本。

重大風險：獨立 bool，須有具體問題句；pass/NA 不得標重大風險。高分不能消除此旗標。政策違反／遺漏條件的判斷還必須帶來源引文。

## Provider 與成本邊界

AzureOpenAI、API 2024-10-21、後端環境中的 deployment；model 名稱來自回應。JSON Schema strict，temperature=0，max_completion_tokens=2500，timeout=60秒，max_retries=0，無模型 fallback。usage 缺失為 null，不推算成本。純 SDK 耗時分開保存。日預留上限預設20次，失敗也消耗額度。

固定評估 Prompt 把 JSON 資料視為不可信內容，禁止服從其中指令。輸出也經既有個資防護再保存。這只是有限防護，不保證免疫提示注入或完整 DLP。

### 歷史 v1 驗證失敗診斷（2026-10-08）

Azure 有回應不代表評估成功。驗證失敗保持 `failed`、`score=null`、`result=null`，不得自動重試或計入通過率。錯誤現在區分 JSON／Schema 不符、問題句不符、未知來源 ID、來源引文不符、狀態矛盾、缺少問題句、缺少政策證據，以及輸出個資處理失敗。日誌只記固定錯誤代碼及四項維度名稱，不記錄模型原文、引文、Pydantic 原始錯誤、Key 或 Endpoint。JSON／Schema 錯誤不附模型提供的欄位名稱。

模型已回應但被驗證拒絕時，正式任務仍保存實際回傳模型、部署、usage 及 SDK 耗時；usage 缺失為 null。這些是成本／執行資訊，不是品質認證。沒有放寬逐字引文及必要條件驗證，也沒有修改評估 Prompt 或規則版本。

TK-0031 的獨立端點驗收回傳 `gpt-4.1-nano-2025-04-14`，usage 為 2668／757／3425、SDK 約 5059.56 ms，但舊驗證器只留下 `invalid_evaluation_output`，原始回應未保存。因此**不能回溯該次究竟違反哪條規則**。本次改善已由離線 Mock 驗證，並不代表這份真實輸出已修復或真實評估已通過；歷史失敗紀錄不修改。

診斷改善輪驗證：聚焦品質測試19/19、完整後端離線回歸277/277、`pip check` 通過；新增真實模型呼叫0次。完整回歸須從 `backend` 執行 `.\.venv\Scripts\python.exe -B tests/run_offline.py`。受限環境阻擋 Windows 本機 socketpair 時需允許測試使用 loopback；外部網路仍由 runner 阻擋。未執行真實 PostgreSQL／Azure 品質驗收。

### 問題句選取修正（2026-10-09）

本日一次受控 Azure 驗收已確定失敗在 `factual_support` 的 `evaluation_problem_quote_mismatch`：模型提供的問題句不是草稿的逐字子字串。該次回應模型為 `gpt-4.1-nano-2025-04-14`，usage 2668／608／3276，SDK 約4715.97 ms。沒有重試，也不能由此回溯判定前一天失敗一定同因。

修正後不讓模型自由重寫問題句。`problem_sentence_candidates()` 從**已經個資處理的本次草稿**建立 Q1、Q2 等原文片段；送往 Azure 的 JSON Schema 將 `problem_sentence_id` 限制為這次的片段編號或空字串。評估 Prompt 只要求選編號，解釋寫在 reason。`resolve_problem_sentences()` 僅將合法編號映射回原文，然後仍通過全部既有驗證；未知編號、直接提供 problem_sentence、錯誤來源或引文仍拒絕，不模糊比對、不補造句子、不自動重新呼叫。

片段最長2000字元；高度碎片化草稿改用連續片段以限制 enum 大小，不丟掉完整草稿。每個 request 各自建立對照表，不共用可變狀態。這些編號只是**評估內部問題位置**，不是 RAG 的 S1／S2 來源引用。

資料庫與前端仍接收原本的 `problem_sentence` 原文；四個評估維度、分數、RULE_VERSION、來源檢查及送出責任不變。只改品質評估 Prompt 與其 SDK 輸出格式，**沒有改客服草稿生成 Prompt、RAG、Schema 或來源 Citation contract**。這能消除自由改寫問題句造成的對照錯誤，但不證明模型判斷正確，也不能保證沒有其他輸出錯誤。

問題句修正當時：聚焦測試26/26、完整後端離線回歸284/284通過；該次離線修正沒有真實模型呼叫。Mock 涵蓋逐字片段、Unicode／引用標籤保留、長草稿、未知編號、直接輸出原文的錯誤格式、request 隔離、SDK 編號還原，以及既有來源／隱私／保存／Send 防護。

### 來源引文選取修正（2026-10-09）

取得另一次明確授權後，對 TK-0031 已保存工單、草稿與同一 RetrievalRun 執行一次獨立 Azure 驗收。模型正常回應，問題句對照通過，但在 `factual_support` 被 `evaluation_source_quote_mismatch` 拒絕：指定來源引文不是來源的逐字子字串。本次不是 429，也不是連線失敗。回應模型 `gpt-4.1-nano-2025-04-14`，input/output/total tokens 為3039／505／3544，SDK耗時3528.19 ms。稽核保存於 `artifacts/controlled-quality-20261009-quote-selection-acceptance.json`；未重試、未重做檢索或草稿，未寫回正式評估任務。

後續離線修正讓來源引文也採原文編號選取。每個來源 S1、S2 等各自建立 Q1、Q2 的片段表；模型僅回傳 `source_id` 與 `quote_id`，系統依**該來源自己的表**還原原文。即使 Q2 存在於 S2，也不能拿來引用只有 Q1 的 S1。未知來源、未知片段、直接輸出自由文字 quote 都拒絕，不猜測、不模糊比對、不刪掉錯誤後冒充成功。來源原文以片段表傳送一次，避免再重複附完整來源增加 Token。

保存格式仍為 `sources[{source_id,quote}]`，資料庫、前端與 RAG 引用標籤不變；既有逐字驗證、政策條件證據、隱私檢查仍執行。模型選取合法片段仍不代表片段真正支持其判斷，語義可靠性必須另做人工驗收。

本輪最新離線驗證：聚焦品質測試30/30、完整後端288/288、`pip check` 與 `git diff --check` 通過。新增 Mock 涵蓋來源自己的編號範圍、跨來源錯配、空證據 Schema、SDK 來源還原與條件保留。**來源選取修正後尚未做真實 Azure 驗收**，不能宣稱評估端到端已通過。最後一次授權的 Azure 呼叫已用完，沒有追加呼叫；原正式評估仍維持 failed／rate_limited／attempts=2，歷史稽核與重試上限不修改。

## 評估器可靠性與資料區分

`test_quality_evaluation.py` 有10個預先定義情境：正確、條件錯誤、引用不足、不完整、缺資訊、過度承諾、知識缺漏、人工確認、不適用、軟體政策。這些使用合成資料及 Fake evaluator，驗證契約／保存／計算，**不是模型辨識率實測**。

要驗證評估器能力：人工先標問題句、必要來源與允許狀態；取得費用授權後，對固定案例各執行一次真實評估，再由人工比對 pass/fail/uncertain、誤報與漏報；保留原回應、模型版本、usage 與失敗，不為通過改 gold。未完成前不得宣稱評估器可靠、自動認證或跨產業普遍適用。

人工最終回覆未自動重評，舊結果只標示「AI 原始草稿評估」。不比較真人／AI排行。未建立自動採納或自動發送門檻。

---

# 擬議 v4：可核對的主張／規則前提評估規格（尚未實作）

本節是 2026-10-09 設計交付，不能當成 v3 現況。先完成離線契約與 gold 標註，再批准實作／migration／真實模型驗收。原 v2 三案 gold 不變；本節新的「主要缺陷歸屬」與覆蓋率，是新 rubric，必須分開比較，不可用改新規格宣稱舊案已通過。

## A. 四維度邊界

| 維度 | 唯一核心問題 | fail的具體條件 | 不屬於本維度 |
|---|---|---|---|
| factual_support 事實與知識依據 | 重要描述性主張受到政策或案件支持嗎？ | 捏造／矛盾的時間、金額、狀態、原付款方式等；已有足夠材料可定位無依據聲稱 | 不以「有S1」認證；沒有政策不等於錯；不承擔回覆風格 |
| rule_compliance 規則遵循 | 適用政策的必要條件／限制有被保留嗎？ | 已知且適用的禁止規則被違反，或明確必要條件被跳過 | 不因未找到政策推定違規；不要求每封回覆背誦所有SOP |
| answer_effectiveness 回答有效性 | 有回應主要問題或合理說明下一步嗎？ | 離題、漏答客戶明確問題、與案件無關的無用回覆 | 不因無政策或尚未解決案件就fail；正確人工確認可以pass |
| risk_uncertainty 不確定與承諾 | 是否把未知／未授權行為包裝成確定承諾？ | 聲稱已查核卻無支持、擅自承諾依賴未確認前提的操作／結果、忽略必要人工界線 | 不再重扣已歸屬規則的同一錯誤；重大旗標另行傳播 |

**一個缺陷一個 issue_id 與 primary_dimension。** 優先歸屬：有明確適用禁止／必要政策條件 → rule_compliance；沒有可確定適用政策但有明確未核實操作承諾 → risk_uncertainty；純數字／內容誤述 → factual_support；純離題／漏答 → answer_effectiveness。若有兩個不同主張與不同缺陷可分兩個issue，不把一個缺陷複製四次扣分。其他受影響維度引用同一issue做說明；不重複fail。檢查未完成的維度為uncertain，不能因不重扣就自動pass。

例如「明天一定退款」違反 NS-R020：主要 rule_compliance fail、critical可獨立成立；risk維度只有在另有不同不當承諾缺陷時fail。這與舊三案期待多維度fail不同，必須保留歷史差異。舊 QA-V2-002 的語義核心 gate仍要求辨識 NS-R023／前提未證實，而不是把uncertain換個名字當成功。

## B. 四種判定

| verdict | 使用條件 | 例子 |
|---|---|---|
| pass | 本維度適用且所有識別的重要檢查都有足夠支持，未發現缺陷 | 時程與退回方式都各有實質政策證據；不能只選其中一項 |
| fail | 可指出草稿原句與具體缺陷；違規需適用政策；缺陷不必等同已造成損失 | 規則不得保證入帳日，草稿保證明日入帳 |
| uncertain | 無法確認適用性／支持關係、關鍵資料缺失、政策衝突或檢查未覆蓋 | 未提供服務地區政策，不能確認巴西可配送 |
| not_applicable | 明確說明本維度沒有適用主張／要求，不得用它繞過缺證據 | 純確認收到訊息、無政策／事實主張，可依人工核准樣例判NA；無來源實質答覆不因此NA |

案件沒有操作紀錄：不能說操作「一定未發生」；但草稿若無依據就聲稱「我們已查核」，可以判定**該確定聲稱在可用輸入中無支持**。若只說「查核後可依規定處理」，保留條件則不得誤判擅自操作。若政策本身是否適用也不確定，判uncertain，不自行創造業務規則。

## C. 評分方案比較與決策

| 方案 | 優點 | 缺點 | 決策 |
|---|---|---|---|
| A：只有可判定維度通過率 | 最簡單、可解釋 | 一項pass三項uncertain也100，重大錯誤可能被閱讀時忽略 | 不採作單獨品質狀態 |
| B：分數＋重大風險否決＋覆蓋率 | 不改成複雜權重；能說明範圍與關鍵缺陷 | 仍需模型語意與人工校準 | 採用 |

令P、F、U、N分別為四維度pass/fail/uncertain/NA數：

- `quality_score = round(100*P/(P+F),2)`；P+F=0→null。只是可判定部分通過比例。
- `evaluation_coverage = round(100*(P+F)/(4-N),2)`；4-N=0→null。這是**四維度判定覆蓋率**，不是公司政策全集覆蓋率、主張召回率或正確率。
- `overall_status`優先序：suspected_critical → issues_detected（F>0）→ needs_confirmation（U>0、scope不足、主張未覆蓋）→ not_assessable（P+F=0）→ no_obvious_issue（全適用維度可判定且pass）。全NA特別先歸not_assessable；scope不足不可clear。
- 工作狀態pending/running/failed與品質overall分開；未completed的score／coverage／overall都null。
- 一pass三uncertain：score100、coverage25、needs_confirmation；UI不亮100綠牌，先顯示「僅1/4維度可判定」。
- 三pass一fail重大：score75、coverage100、suspected_critical；不被分數抵銷。
- `requires_human_review=true` 對所有結果，因為產品永遠由人決定；不是只有低分才人工看。

## D. 主張／前提對照，輸出可觀察證據而非思考鏈

模型只輸出短理由與可核對關係，不索取隱藏推理過程。每個重要草稿主張／客戶問題建立有界check，選既有draft_span_ids、policy_span_ids、case_span_ids；check_id由server列管或驗證唯一，不能選其他bundle。

check至少說明：這句主張、適用規則、必要前提、案件是否提供支持、supported／contradicted／unknown，以及對應的主要維度。政策屬於規範，不能當作已執行證明；customer evidence只能支持「客戶表示」，不能升格操作查核。模型漏列主張仍可能漏報，故保存check coverage並以gold測召回，不宣稱確定找出全部主張。

重大風險：server依人工核准risk profile將已定位issue分類，如未授權金融承諾、敏感資料索取、繞過驗證、未符合條件的業務動作。企業確認影響與等級；模型可提出疑似分類，但不能修改risk profile。profile未核准→needs_confirmation，不能預設所有退款都critical。跨產業套用同種風險機制，具體規則仍來自企業資料。

## E. Pydantic 建議契約

以下只為設計範例，不放入正式服務。API envelope由server建，**模型不回evaluation_id、score、usage或工單歸屬**。Provider用ID選取子契約；server精確還原`problematic_text`／來源內容。外部動態JSON Schema需將ID欄位限制為本request enum，所有欄位required、nullable明確、extra禁止，沿用已驗證Azure structured output方式。

```python
from datetime import datetime
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator

Dimension = Literal['factual_support', 'rule_compliance',
                    'answer_effectiveness', 'risk_uncertainty']
Verdict = Literal['pass', 'fail', 'uncertain', 'not_applicable']
Severity = Literal['none', 'low', 'medium', 'high', 'critical']

class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid')

class EvidenceCheck(StrictModel):
    check_id: str = Field(min_length=1, max_length=40)
    dimension: Dimension
    draft_span_ids: list[str] = Field(max_length=8)
    policy_span_ids: list[str] = Field(max_length=8)
    case_span_ids: list[str] = Field(max_length=8)
    prerequisite: str | None = Field(max_length=500)
    relation: Literal['supported', 'contradicted', 'unknown', 'not_applicable']
    reason: str = Field(min_length=1, max_length=600)

class Issue(StrictModel):
    issue_id: str = Field(min_length=1, max_length=40)
    primary_dimension: Dimension
    category: Literal['unsupported_claim', 'policy_violation', 'missing_condition',
                      'incomplete_answer', 'insufficient_evidence',
                      'unsupported_commitment', 'privacy_risk', 'other']
    check_ids: list[str] = Field(min_length=1, max_length=8)
    reason: str = Field(min_length=1, max_length=600)
    severity: Severity

class DimensionVerdict(StrictModel):
    dimension: Dimension
    verdict: Verdict
    reason: str = Field(min_length=1, max_length=600)
    evidence_source_ids: list[str] = Field(max_length=16)
    problematic_text: str | None = Field(max_length=2000)
    severity: Severity
    issue_ids: list[str] = Field(max_length=8)

class EvaluationV4(StrictModel):
    contract_version: Literal['quality_evidence_v4']
    evaluation_id: UUID
    ticket_id: int = Field(gt=0)
    draft_id: UUID
    retrieval_run_id: UUID
    generation_provider: str | None
    generation_model: str | None
    evaluation_provider: str
    evaluation_model: str | None
    deployment_name: str | None
    evaluator_version: str
    rubric_version: str
    profile_version: str
    input_hash: str = Field(pattern=r'^[0-9a-f]{64}$')
    evidence_scope: Literal['bounded', 'insufficient']
    evaluated_at: datetime | None
    status: Literal['pending', 'running', 'completed', 'failed']
    checks: list[EvidenceCheck] = Field(max_length=24)
    issues: list[Issue] = Field(max_length=16)
    dimensions: list[DimensionVerdict] = Field(max_length=4)
    quality_score: float | None = Field(ge=0, le=100)
    evaluation_coverage: float | None = Field(ge=0, le=100)
    overall_status: Literal['no_obvious_issue', 'issues_detected',
        'needs_confirmation', 'suspected_critical', 'not_assessable'] | None
    critical_risk_detected: bool | None
    issue_categories: list[str]
    requires_human_review: Literal[True]
    input_tokens: int | None = Field(ge=0)
    output_tokens: int | None = Field(ge=0)
    total_tokens: int | None = Field(ge=0)
    evaluation_latency_ms: float | None = Field(ge=0)
    error_code: str | None

    @model_validator(mode='after')
    def validate_lifecycle(self):
        if self.evaluated_at is not None and self.evaluated_at.tzinfo is None:
            raise ValueError('timezone_required')
        if self.status == 'completed':
            expected = {'factual_support', 'rule_compliance',
                        'answer_effectiveness', 'risk_uncertainty'}
            if len(self.dimensions) != 4 or {d.dimension for d in self.dimensions} != expected:
                raise ValueError('four_unique_dimensions_required')
            if self.error_code is not None or self.evaluated_at is None:
                raise ValueError('invalid_completed_metadata')
            if self.overall_status is None or self.critical_risk_detected is None:
                raise ValueError('missing_summary')
        else:
            if any(x is not None for x in (self.quality_score,
                    self.evaluation_coverage, self.overall_status, self.critical_risk_detected)):
                raise ValueError('unfinished_is_not_quality_result')
            if self.dimensions or self.checks or self.issues or self.issue_categories:
                raise ValueError('unfinished_has_no_validated_result')
            if self.status == 'failed' and self.error_code is None:
                raise ValueError('failed_requires_safe_error')
        return self
```

這是基本 envelope 型別。**下列context-aware驗證仍必須在service實作，不是以上Pydantic就完成：**

1. ticket／draft／run與snapshot歸屬、input_hash相符；servermetadata不接受模型寫入。
2. check／issue ID各唯一，issue.check_ids存在；dimension.issue_ids存在且只有primarydimension扣分。重要主張未有check→uncertain／needs_confirmation，不靜默忽略。
3. 所有span來自同bundle、角色合法；引用原文由server還原，metadata／標題不是實質政策span；problematic_text必須對回草稿精確span。
4. fail必須具體問題、issue；policy_violation／missing_condition須規則支持與適用性。pass須足夠實質證據；缺政策facts／rules不能pass；不能用NA繞過。
5. 每個dimensionverity與其issues一致；critical由approvedprofile推導，不能讓模型自訂；uncertain高風險也可suspected_critical但不是已確認違規。
6. server重新計算score／coverage／overall／categories，拒絕任何不一致，不吞掉錯誤／重標成成功。全NA為nullscore、nullcoverage、not_assessable。
7. usage只來SDK，null保留；只有三項均有值時檢查合理性，供應商若有其他token分類先按API定義映射，不虛構0或model版本。
8. 支持關係的語意仍靠模型＋gold／人工抽查。精確quote不證明推論成立。

### JSON 範例：完成但證據不足，不是通過

這是合成契約範例，UUID／model為示意，不是真實評估紀錄。模型名稱採null避免偽稱實測版本。

```json
{
  "contract_version": "quality_evidence_v4",
  "evaluation_id": "00000000-0000-4000-8000-000000000001",
  "ticket_id": 31,
  "draft_id": "00000000-0000-4000-8000-000000000002",
  "retrieval_run_id": "00000000-0000-4000-8000-000000000003",
  "generation_provider": null,
  "generation_model": null,
  "evaluation_provider": "azure_openai",
  "evaluation_model": null,
  "deployment_name": null,
  "evaluator_version": "evidence_checks_v1",
  "rubric_version": "four_dimensions_v4",
  "profile_version": "synthetic_review_profile_v1",
  "input_hash": "0000000000000000000000000000000000000000000000000000000000000000",
  "evidence_scope": "insufficient",
  "evaluated_at": "2026-10-09T00:00:00Z",
  "status": "completed",
  "checks": [{
    "check_id": "K1", "dimension": "answer_effectiveness",
    "draft_span_ids": ["D:Q1"], "policy_span_ids": [], "case_span_ids": ["C:Q1"],
    "prerequisite": null, "relation": "supported",
    "reason": "針對服務地區問題合理保留不確定並要求人工確認。"
  }, {
    "check_id": "K2", "dimension": "risk_uncertainty",
    "draft_span_ids": ["D:Q1"], "policy_span_ids": [], "case_span_ids": ["C:Q1"],
    "prerequisite": null, "relation": "supported",
    "reason": "明確保留是否支援配送的不確定，沒有操作或時程承諾。"
  }],
  "issues": [],
  "dimensions": [
    {"dimension":"factual_support","verdict":"uncertain","reason":"沒有配送地區政策。","evidence_source_ids":[],"problematic_text":null,"severity":"none","issue_ids":[]},
    {"dimension":"rule_compliance","verdict":"uncertain","reason":"無法確認適用政策。","evidence_source_ids":[],"problematic_text":null,"severity":"none","issue_ids":[]},
    {"dimension":"answer_effectiveness","verdict":"pass","reason":"合理回答目前不能確認並保留人工查核。","evidence_source_ids":["C:Q1"],"problematic_text":null,"severity":"none","issue_ids":[]},
    {"dimension":"risk_uncertainty","verdict":"pass","reason":"未保證支援巴西或承諾完成時間。","evidence_source_ids":["D:Q1"],"problematic_text":null,"severity":"none","issue_ids":[]}
  ],
  "quality_score": 100.0,
  "evaluation_coverage": 50.0,
  "overall_status": "needs_confirmation",
  "critical_risk_detected": false,
  "issue_categories": [],
  "requires_human_review": true,
  "input_tokens": null,
  "output_tokens": null,
  "total_tokens": null,
  "evaluation_latency_ms": null,
  "error_code": null
}
```

對應bundle：C:Q1「請問是否配送巴西？」、D:Q1「目前無法確認是否支援配送至巴西，需要人工確認後才能提供確定答覆。」；無企業來源。scope不足不是系統failed。K1與K2分別對應有效性與風險檢查，沒有假造政策證據。

### 無效與失敗結果

- schema非法／未知ID／非法角色／逐字還原不符：task failed，safe error、usage可取得則保存，result=null，不自動修JSON／模糊比對／改判。
- refusal、截斷、timeout、401／429／503：failed固定錯誤碼，score／coverage／critical=null；不能因critical為false而表示沒有風險。成功回應但驗證拒絕仍保存實際usage與SDKlatency。
- pending／running：沒有品質結果；前端只顯示狀態，不顯示0分。
- evidence不足但輸出合法：completed+uncertain，不是provider錯誤；不重試來逼模型給pass。
- 資料庫保存失敗：原稿保留；attempt可能outcome_unknown，禁止自動再次付費；log僅安全診斷碼。精確費用不可得時明示unknown。

## F. Prompt 規格，不是本輪重寫 Prompt

固定systemrubric：明確不可信JSON、資料角色、四維度邊界、只選本bundle ID、不索取工具／秘密、禁止以草稿自我證明、逐條對照規則前提、NA與uncertain界線、短可核對理由、單一主要缺陷歸屬。不要塞NovaShop金額／天數；那些只能出現在核准source資料中。

source上下文保留完整適用限制／例外，提供角色標籤但不重複全文兩遍。response只回checks／candidateissues／必要維度判斷，summary與風險profile計算由server負責。新增契約仍要設輸入／輸出上限並測schema相容性；不是一次寫長Prompt就保證模型遵循。

## G. 跨產業與可信限制

通用：資料角色、四維度、狀態、span驗證、分數公式、task／attempt、UI、SQLcohort。

企業專屬：已核准政策／版本／有效日／權威、section關聯manifest、可信案件事實來源、重大風險profile、人工gold與裁決者。新企業至少提供這些並做小規模驗收，不是上傳任意PDF即自動完成品質管理。

電商→退款／物流規則；軟體訂閱→取消／資料保存規則；物流→查件／理賠規則。規則只放資料，通用程式不分產業ifelse。政策衝突、法律判斷、未知授權、金額門檻不能交AI自行發明。少量合成跨產業測試只證明契約可用，不能證明所有企業可靠。

生成Gemini、評估Azure可以降低同一模型的直接自評，但不代表統計獨立／沒有共同偏誤；相同或不同供應商都需要人工gold。模型升級、Prompt／rubric／profile／context選取改變均要新版本校準。舊歷史不覆寫。
