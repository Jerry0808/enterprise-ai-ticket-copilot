# Phase 4.5 — Canonical Knowledge Migration Audit（正式知識遷移稽核）

日期：2026-10-04。狀態：**SUPERSEDED — Option A approved（已由限定範圍決策取代）**。
以下保留決策前盤點。使用者已批准 Option A；目前分類與成果以 `CANONICAL_KNOWLEDGE_PHASE4_5.md` 及 `canonical_documents.json` 為準，不再是業務阻擋。
基準：`545624d24b8b960ec552d64f1a0b75377a6f2a1a`。

這是舊知識分類及待決策紀錄，不是已啟用的 Policy Registry、正式政策或 v2 驗收報告。
唯一盤點來源為 `backend/seed_knowledge.py::knowledge_items` 的 30 篇原文；以靜態讀取方式檢查，未執行種子。
未修改原 30 篇、Phase 1–4 PDF／manifest／extraction／chunks 或正式產品路徑。

## 分類語意

- MIGRATE：既有實質規則適合保留；不代表整篇可自動列為權威政策。
- MIGRATE_WITH_REFRAMING：可保留安全原則，但需移除非電商情境；改寫必須保留條件與禁止事項。
- LEGACY_ONLY：只作歷史／舊評估參考，不進正式 NovaShop corpus。
- NEEDS_BUSINESS_DECISION：原文依賴未提供的政策或產品能力；不得自行填入細節。
- DEPRECATE：本次沒有直接判定應刪除的資料；分類不等於刪除原文或舊評估。

## 全部 30 篇盤點

| KB ID | 原標題 | 分類 | 處理判斷 |
|---|---|---|---|
| KB-PAY-001 | 付款失敗排查 SOP | MIGRATE | 保留條件式排查與禁止保證；操作步驟屬 SOP，不包裝為退款政策。 |
| KB-PAY-002 | 付款驗證與安全資訊蒐集 | MIGRATE | 保留不得索取完整卡號／驗證祕密；不新增付款驗證能力。 |
| KB-PAY-003 | 重複扣款確認與處理 | MIGRATE | 保留實際入帳／授權區分及轉交前置條件。 |
| KB-PAY-004 | 付款處理中狀態說明 | MIGRATE | 保留勿重複付款、處理中不等於成功、不保證時程。 |
| KB-PAY-005 | 不支援的付款方式處理 | MIGRATE | 只依結帳頁可確認選項；不新增支援方式、幣別或地區。 |
| KB-ACC-001 | 帳號登入與密碼重設 | MIGRATE | 保留登記信箱核對與既有恢復指引，不索取祕密。 |
| KB-ACC-002 | 帳號鎖定與企業登入排查 | MIGRATE_WITH_REFRAMING | 隔離 SSO／企業入口規則；不得把移除 SSO 改寫成保證一般帳號可解鎖。 |
| KB-ACC-003 | 變更帳號登入信箱 | MIGRATE_WITH_REFRAMING | 保留先驗證再變更；移出組織管理員／SSO，不創造新的恢復方式。 |
| KB-ACC-004 | 雙因素驗證問題處理 | MIGRATE | 保留核准方式與安全限制；備援方式不可自行列清單。 |
| KB-ACC-005 | 可疑登入活動與帳號安全 | MIGRATE | 保留安全風險與條件式轉交；不保證改密碼即可排除風險。 |
| KB-TEC-001 | 功能無法正常使用排查 | MIGRATE_WITH_REFRAMING | 移出方案差異；保留安全重現、避免重複交易與條件式技術處理。 |
| KB-TEC-002 | 應用程式無法開啟或啟動 | NEEDS_BUSINESS_DECISION | 全篇依賴原生 App、版本更新、初始化及本機同步資料；NovaShop 是否提供 App 尚未定義。 |
| KB-TEC-003 | 登入頁面與網站錯誤排查 | MIGRATE_WITH_REFRAMING | 網站排查可用，SSO 排除條件只留在歷史來源；不把憑證問題判定為故障。 |
| KB-TEC-004 | 網路連線與服務中斷排查 | MIGRATE_WITH_REFRAMING | 保留可信網路與必要防護；不把企業 IT 管理員變成 NovaShop 的承諾。 |
| KB-TEC-005 | 瀏覽器與裝置相容性確認 | NEEDS_BUSINESS_DECISION | 原文依賴正式支援清單／最低版本，repo 未提供該清單；不得自行指定受支援瀏覽器。 |
| KB-ORD-001 | 訂單配送查詢流程 | MIGRATE | 保留最新可確認狀態、預估非保證與條件式轉交。 |
| KB-ORD-002 | 配送延遲處理 | MIGRATE | 保留承運商查詢條件；不補新的日期、補償或重寄承諾。 |
| KB-ORD-003 | 配送地址錯誤或變更 | MIGRATE | 保留出貨／身分前置條件；不保證可改址。 |
| KB-ORD-004 | 包裹顯示送達但未收到 | MIGRATE | 保留查件與禁止未查證退款／補寄；不推定包裹遺失。 |
| KB-REF-001 | 退款申請處理原則 | MIGRATE | 保留資格人工確認、原付款方式及核准後通常 5–10 工作天；不是保證入帳日或完整退款資格表。 |
| KB-REF-002 | 退款處理時間查詢 | MIGRATE | 保留核准／處理日核對與超期／狀態異常轉交條件。 |
| KB-REF-003 | 部分退款說明與核對 | NEEDS_BUSINESS_DECISION | 依賴退款計算基礎、折扣、稅費、不可退項目；repo 沒有對應的正式適用規則。 |
| KB-REF-004 | 退款申請未通過的說明 | NEEDS_BUSINESS_DECISION | 必須確認是否存在正式申覆流程；不能把可確認的選項改成必然存在的服務。 |
| KB-GEN-001 | 政策資訊查詢與回覆原則 | MIGRATE_WITH_REFRAMING | 移出方案情境；保留已發布／版本／衝突／人工確認界線。 |
| KB-GEN-002 | 產品與服務資訊說明 | MIGRATE_WITH_REFRAMING | 不新增整合／顧問能力；只保留已提供與未提供能力須據實說明的原則。 |
| KB-GEN-003 | 價格、方案與計費資訊 | LEGACY_ONLY | SaaS 訂閱／用量／企業報價不是已定義 NovaShop 電商政策；EVAL-019 留作歷史案例。 |
| KB-GEN-004 | 服務地區與可用性查詢 | NEEDS_BUSINESS_DECISION | 沒有正式地區／平台可用性清單；移出方案與特殊部署仍不能創造配送地區。 |
| KB-OTH-001 | 非支援範圍請求處理 | MIGRATE_WITH_REFRAMING | 移出特殊產品／合作暗示；保留不得虛構替代方案與人工核對範圍。 |
| KB-OTH-002 | 法律、法規與正式文件詢問 | MIGRATE | 僅內部 SOP，保留不得自行作法律判斷或揭露資料；不是客服對外法律保證。 |
| KB-OTH-003 | 人工升級與跨團隊轉交指引 | MIGRATE | 僅內部 SOP，保留高風險及不得承諾結果／時間；不是系統已實作的派工功能。 |

合計：MIGRATE 16、MIGRATE_WITH_REFRAMING 8、LEGACY_ONLY 1、NEEDS_BUSINESS_DECISION 5、DEPRECATE 0。
24 篇為遷移候選，不是已完成的 canonical 文件／章節數。

## 為何需要人工決策

新正式文件的唯一來源要求，不能以「依另一本正式政策」代替不存在的適用條件。
同時也不必為了完成 RAG 而新增退款計算、原生 App、支援版本或申覆服務。
缺口本身不是舊檢索程式的 bug；它是從歷史 FAQ 升格至單一正式語料時暴露的業務範圍問題。

### 選項 A：有限範圍的正式合成政策（建議）

- 24 篇候選進行規則拆分及保守重構。
- 另 5 篇暫不進正式 corpus；保留為待決策／歷史資料，並非刪除。
- 不定義 App、不新增支援版本表、地區表、部分退款計算或申覆程序。
- 可保留通用安全原則為 SOP／Guidance，但明確寫「目前文件未定義，需人工確認」，不得暗示缺失政策存在。
- 支援清單、退款範圍等案件只提供詢問／核對／人工處理，不產生資格判斷或支持保證。
- 新 v2 dataset 必須包含來源不足的負向／人工處理案例；舊 EVAL-009、019 不能冒充正式 NovaShop 正向命中案例。
- EVAL-011 不能再把「找到正式支援清單」當成功標準，因為清單尚不存在。
- 文件命名不暗示尚未定義的取消權利；不另造取消期限或資格。

### 選項 B：由 Product Owner 提供缺失規則

提供並明確批准 App 範圍、支援清單、服務地區、退款計算與是否有申覆流程。
之後才將新增規則納入版本化文件；不得由 Codex 猜測，也不得沿用舊 Gold Dataset 作為批准依據。
這會增加業務規則與評估變數，不是單純技術遷移。

### 選項 C：保留現況，延後 canonical cutover

Article RAG 保持正式路徑，舊 PDF 保持離線歷史快照。
不宣稱已完成唯一正式文件來源遷移；不進入 Phase 5–11。

## 來源層級設計邊界（待落實）

Authoritative Policy > Internal SOP > Derived Guidance。
原「文章」不是權威層級：同一篇可能同時含政策限制、操作步驟及說明。
需按實質規則分層，不可只依檔名或 KB 類別提升權威。
SOP 不新增資格／期限／金額；FAQ 不覆蓋政策。
Registry 的 rule text 將作為文件生成的同一份正文，不另手寫第二套相異規則。
未發布、未批准、待決策項目不得進入 active corpus 或 embedding。

## 本次停止界線

本次已執行基準驗證：後端單元測試 197 項通過、前端呈現測試 21 項通過、瀏覽器互動回歸 3 項通過。瀏覽器測試使用模擬 API，不是 PostgreSQL、Gemini 或 Gmail 的真實整合驗收。這些結果不代表 Phase 4.5 驗收完成。

已完成：基準核對、30 篇原文盤點與分類、業務缺口／選項紀錄。
未完成：Registry、canonical 文件、legacy 到正式 section 映射、PDF 重建、v2 extraction／chunking／evaluation mapping。
Phase 4.5 尚未 PASS；不得建立 milestone commit 宣稱已完成遷移。
未進入 Phase 5–11，未改資料庫、既有 corpus、正式 workflow、前端或 Gemini 設定，未呼叫外部 AI／郵件，未推送。
