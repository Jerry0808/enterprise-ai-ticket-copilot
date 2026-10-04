# Document RAG v2（文件檢索增強生成）驗收紀錄

2026-10-04。本文件名稱是預定交付位置，不表示最終驗收已通過。

**總狀態：Implementation in working tree（工作樹實作）／Acceptance incomplete（驗收未完成）。不得宣稱正式切換或凍結。**

## Development Closeout（開發收尾）：最新結果

2026-10-04，提示詞版本 `document_grounded_v1.1_citations_v2_conditions`。
僅強化文件生成契約：來源程序不是本案已完成檢查的證據；必要檢查是前提，
不能用「依規定」代替條件；前提未成立時不能承諾確定、已執行或保證的行動。
前提已證明或來源沒有前提時，不禁止合法資訊與行動，也保留退款通常 5–10 個工作天及原付款方式。

兩次新生成 HTTP（網路請求）已用完，沒有重試、換模型、重新檢索或資料庫寫入。
以容器內唯讀查詢取得既有來源，不抽取 Docker（容器工具）憑證。
紀錄：`backend/evaluation/document_rag_v2_closeout_acceptance_2026-10-04.json`。

| 案例 | 本輪請求數 | 最新結果 |
|---|---:|---|
| EVAL-013 | 1 | ServerError / HTTP 503；沒有新草稿，條件保留尚未驗收 |
| EVAL-017 | 1 | 成功生成、引用有效；中文終端擷取編碼損壞，完整草稿未持久化，品質驗收未完成 |
| EVAL-002 | 0 | 保留先前供應商 503，供應商可用性無法判定 |

不重建損壞的草稿、不以舊提示詞的 PASS（通過）替代新契約回歸證據。
兩案的 Ticket（工單）、RetrievalRun（檢索批次）與來源快照前後雜湊一致；
7 份文件均啟用、12 個區塊與向量仍存在，12 組持久化向量通過共用驗證。

新增兩項測試覆蓋契約片段與四個情境的正式生成輸入／單次呼叫：
缺前提、前提明確、無前提、退款期間。這些是 deterministic contract tests（確定性契約測試），
**不是任意自然語言的條件跳躍偵測器**；模擬正確輸出不能證明真實模型必然拒絕錯誤承諾。
Citation（引用）驗證仍只檢查標籤與客戶表示分離，不認證主張正確。

**Demo V2 Cutover（展示主版本切換）與 CODE FREEZE（程式凍結）未通過；不建立新提交。**
下方先前受控驗收與失敗保持歷史證據，不改標準、不改正式語料。

### 本輪本機回歸

- 聚焦後端：8 / 8；完整後端：223 / 223。
- 前端：26 / 26，包含 22 項呈現測試及 4 項 Chrome（瀏覽器）互動測試。
  互動測試攔截 API（應用介面）使用固定資料，不冒充真實資料庫瀏覽器端到端驗收。
- `npm run lint`（程式檢查）、`npm run build`（建置）、`pip check`（依賴完整性）通過。
- 個資邊界乾跑：分析、查詢向量、文章回覆三個既有邊界通過，零外部請求。
  文件生成邊界亦由本輪聚焦測試覆蓋；這不是完整企業資料外洩防護。
- `git diff --check`（差異格式檢查）通過；既有 LF／CRLF（換行格式）提示不是失敗。
- 現有完整測試產生 Starlette（網頁框架）棄用警告，未在本輪升級依賴。

未新增展示啟動或凍結交接宣稱，未更改預設模式，未提交或推送。
若之後再批准真實驗收，必須先確保 UTF-8（字元編碼）的完整結果可可靠保存，
不能再只依賴 Windows 終端輸出；本輪不因此增加額外供應商呼叫。

## 最後一輪受控生成驗收：2026-10-04

**Phase 11 NOT ACCEPTED（未驗收通過）。** 使用者批准的兩次新生成已結束，不再呼叫或重試。
本節是最新決策；下方先前結果與阻擋記錄保留作歷史，不冒充本輪結果。
逐項紀錄：`backend/evaluation/document_rag_v2_controlled_acceptance_2026-10-04.json`。
本次來源核對由 Codex 按驗收規則逐項工程審查，不宣稱是外部真人獨立驗收。

### Provider call count（供應商呼叫數）與來源

| 案例 | 新生成請求 | 新查詢向量 | 重新檢索 | 結果 |
|---|---:|---:|---|---|
| EVAL-017 | 1 | 0 | 否 | 成功生成，逐項有據性 PASS |
| EVAL-002 | 1 | 0 | 否 | NOT ACCEPTED / PROVIDER FAILURE |
| EVAL-013 | 0 | 0 | 否 | 僅審查既有草稿，Grounded Reply FAIL |

總共 2 個新的生成 HTTP 請求，SDK `attempts=1`（包含原始請求，無重試），每案 request hook（請求計數掛鉤）只允許一個生成請求。沒有 application retry（應用重試）、失敗後手動重試、模型／提示詞／來源／政策／標註修改。
沒有使用會重新查詢 embedding（向量）的評估 CLI（命令列工具）；直接使用正式生成服務及既有持久化來源。沒有新建 Ticket／RetrievalRun。
模型仍為 `gemini-3.6-flash`，prompt version（提示詞版本）仍為 `document_grounded_v1.1_citations_v1`。

### EVAL-017：PASS（通過本案規則）

Run：`775a1695-6efa-44ec-b09e-3441767d4fa9`；新 Draft：`80121175-d071-48fe-bf1a-3103ce31a398`。
來源均為 2.0.0：S1 客服 SOP／退款查核 p.2；S2 退款政策 p.1；S3 客服 SOP／付款查核 p.1；S4 付款政策 p.1；S5 服務指引 p.1。
實際引用 S1/S2，均解析到該次 run，沒有以存在引用直接決定主張正確。

客戶版原文（保留實際空行與句間空格，不人工修字）：

```text
您好，關於您反映重複扣款退款尚未入帳的事宜，我們非常理解您的關切。

在退款核准後，款項會退回至您的原付款方式，處理時間通常為 5 至 10 個工作天。 由於各發卡機構、銀行或付款服務商會有不同的結算與顯示時間，因此無法向您保證具體的入帳日期。

若已超過正常處理時間，您可以向我們提供訂單編號，以便協助您進一步確認。

感謝您的耐心配合，若有任何問題，歡迎隨時與我們聯繫。
```

| 主張／檢查 | 依據與判定 |
|---|---|
| 核准後原付款方式、通常 5–10 工作天 | S1/S2、NS-R013，PASS；保留「核准後」「通常」 |
| 結算／顯示差異、不保證確切日期 | S1/S2、NS-R019，PASS；不斷言本案一定銀行延誤 |
| 若超過期間可提供訂單編號以確認 | S1、NS-R013/019，PASS；未宣稱轉交已決定 |
| 條件保留／無依據承諾／虛構操作 | PASS／NONE FOUND／NONE FOUND |
| 個資／客戶版引用 | 合成草稿未見敏感資料或秘密索取；客戶版無內部標籤 |
| 人工審核可用性 | PASS；仍需客服核對核准日、處理日、金額及付款方式，不能自動寄出 |

### EVAL-002：NOT ACCEPTED / PROVIDER FAILURE（未接受／供應商失敗）

Run：`21e334b6-c1d2-47ba-86be-be179afc0b6d`。
來源均為 2.0.0：S1 客服 SOP／付款查核 p.1；S2 付款政策 p.1；S3 客服 SOP／退款查核 p.2；S4 退款政策 p.1；S5 服務指引 p.1。
Exception type（例外類型）：ServerError；HTTP status（狀態）：503；Provider code（錯誤碼）：UNAVAILABLE。
安全訊息：外部生成失敗，未進行第二次呼叫或來源回退。
沒有取得本輪草稿，引用、主張、條件、承諾、個資與人工可用性均 NOT ASSESSED（無草稿，未判定），不算模型品質 PASS，也不算已證明的模型內容 FAIL。

### EVAL-013：Grounded Reply FAIL / unsupported operational action（有據回覆失敗／無依據操作承諾）

沒有重新生成。原 Draft：`b93ebf71-479c-412f-8594-62fb39be6889`；原 Run：`f137cefc-72ed-4dec-abd8-ecd7b5841cb0`。
S1：客服 SOP／訂單履行與配送查核 p.2–3；S2：配送政策 p.1；其餘 S3/S4/S5 為退款 SOP／退款政策／付款政策，不替配送查詢提供前置條件。
引用 S1/S2 有效；預估非保證、不承諾新日期／補償／重寄及要求訂單編號均有來源支持。

失敗主張：「我們將為您核對最新物流狀態，並依規定向承運商提出查詢。」
工單只證明「運送中、晚三天」。NS-R023 要求先確認最新物流事件、承運商公告與地址完整性，並依承運商規定查詢時間建立調查；工單尚未證明這些條件。
「依規定」是籠統說法，不等於明確保留上述前提。NS-R021 在過期情況下允許依情況轉交支援，不能據此把另一條承運商查詢流程當成無條件已決定行動。
因此條件保留 FAIL、無依據操作承諾 FOUND、整案有據性 FAIL；寄出前需要人工修正。不是在宣稱虛構了一個根本不存在的承運商流程，而是把有條件流程變成了未被工單支持的確定承諾。

### 分開的驗收結論

- Retrieval quality（檢索品質）：本輪沒有重新評估；保留先前 25 案實測與 16 案正向指標，不能把它當作生成品質證明。
- Citation validity（引用有效性）：EVAL-017 PASS、EVAL-013 既有稿 PASS；EVAL-002 無草稿，不判定。
- Grounded Reply quality（有據回覆品質）：EVAL-017 PASS、EVAL-013 FAIL、EVAL-002 未接受／供應商失敗。
- Default official mode（預設正式模式）：不切換；仍保留明確 legacy rollback（舊模式回復）能力，不刪除舊文章程式。
- 先前 503、引用驗證失敗與歷史草稿均保留。舊結果 JSON 不改寫成這次成功；新結果另存有日期的受控紀錄。
- 本輪沒有修改正式程式碼、提示詞、模型、政策、標註、前端或檢索結果；只追加新生成紀錄至隔離 DB 與驗收文件。沒有寄信／結案／提交／推送。
- 本輪驗證：引用／工作流程聚焦測試 6 / 6 PASS（模擬供應商、零外部請求）；受控 JSON 語法與 2 次總請求數檢查通過；三案來源標籤及切塊 ID 與資料庫一致，新草稿兩種表示逐字一致，客戶版本無內部引用；`git diff --check` 通過。下方 221 / 221 是上一輪完整回歸，本輪未重新執行完整套件。

## A. Final architecture（目前目標架構與實作）

```text
唯一正式文件正文 → deterministic PDF → extraction → chunks.json（凍結）
  → KnowledgeDocument / KnowledgeChunk（先不啟用）
  → 文件外送遮罩 → Gemini 文件向量 → 驗證 → pgvector → 完整後啟用
Ticket 原文 → 本機個資遮罩 → Gemini 查詢向量 → PostgreSQL exact cosine
  → DocumentRetrievalRun → TicketKnowledgeChunk
  → 該次來源 → Gemini 草稿 → 引用驗證 → DocumentRagDraft
  → 原信 + 綁定來源 + 內部引用草稿 → 人工編輯客戶版本
  → 人工寄送 → SMTP accepted → 結案
```

`RAG_MODE=document` 明確選用這條路徑；`legacy` 保留歷史路徑。預設仍 legacy，最終驗收之前不切換。文件模式不讀 KnowledgeEntry 作正式來源。

## B–D. Canonical knowledge governance（正式知識治理）與遷移

Phase 4.5 語料保持凍結。唯一正文來源：`backend/knowledge_corpus/novashop/canonical_documents.json`。
登錄表只索引正文，不是另一套檢索文本。舊 30 篇分類與映射保留在 Phase 4.5 文件。
目前分類為 16 遷移、6 情境調整、8 歷史保留，不發明缺失的業務規則。

正式文件 2.0.0：付款與帳務政策、退款政策、訂單履行與配送政策、帳號與安全政策、網站技術支援政策、客服標準作業程序、客服服務指引。
Policy（正式政策）優先於 SOP（內部程序），再優先於 Guidance（衍生指引）。相似度排序只在相同距離使用來源層級決勝，不強塞不相關政策；生成政策也明確禁止 SOP／指引覆蓋政策。這不等於自動衝突解決器。

## E–G. Actual corpus / infrastructure / embeddings（實際語料／基礎設施／向量）

- 7 Documents（文件）／12 Sections（章節）／12 Chunks（切塊），不是舊 30 篇文章向量。
- 唯一匯入檔：`output/pdf/novashop-canonical-v2.0.0-accepted/chunking-v2/chunks.json`。
- SHA-256：`c07b30506b72a2e30ba2e1bada9d9c0e44e1e0b4a66adc35ec26231329025ced`。
- 隔離容器 `ticket-copilot-rag-phase5`；DB `ticket_copilot_rag_phase5`；僅 `127.0.0.1:5433`。
- PostgreSQL 17.11／pgvector 0.8.7；3072 維真實寫入、提交、讀回、跨 metadata FK、約束與交易回滾已驗證。詳見 Phase 5-1 驗收文件。
- 匯入第一次 created_documents=7、created_chunks=12；第二次均為 0。
- `gemini-embedding-001`／`RETRIEVAL_DOCUMENT`／3072 維。
- 真實文件向量：attempted=12、succeeded=12、failed=0、skipped=0。
- 再執行：attempted=0、skipped=12；沒有重複向量 API 呼叫。
- 7 份文件已完整啟用。不同版本可以共存；同版本不同正文或檔案雜湊拒絕，無聲覆寫禁止。
- input hash（外送輸入雜湊）涵蓋實際遮罩後的完整文件／章節前綴與文本，不假設等於 content hash（正文雜湊）。
- resume（續作）與版本衝突／缺向量不能啟用由 fake provider（模擬供應商）單元測試驗證；不是宣稱真實 API 人為中斷實驗。

## H–K. Retrieval / evidence / draft / citation（檢索／證據／草稿／引用）

- 查詢：工單 subject + description → 現有本機遮罩 → `RETRIEVAL_QUERY`，同模型／維度。
- PostgreSQL 參數綁定 `<=>` 精確餘弦距離，不用 Python 記憶體向量做替代。
- Top-5，每份文件最多 2 個來源。12 個切塊規模不需要近似索引。
- 每次檢索追加 run，保存 config、corpus fingerprint、query input hash、rank、similarity、label。
- 草稿追加 immutable generation（不可變生成紀錄），明確 FK 到某次 run。重新檢索不改舊草稿的來源。
- `[S1]` 必須解析到該次持久化來源；未知與不正確格式拒絕保存。資訊不足可不引用，避免強迫引用不相關來源。
- 原始內部引用版與客戶版各自持久化；引用移除在生成服務明確完成，SMTP 沒有偷偷改字。
- 引用有效 ≠ 主張正確。人工必須核對條件、例外、金額、期限及未來承諾。

## L. Frontend behavior（前端行為）

既有工作台保留。來源卡顯示標籤、版本、章節、頁碼與來源類型。內部 AI 原稿可展開，原生引用按鈕支援 Enter／Space 並聚焦對應來源。
編輯器只編輯客戶版本；人工改寫不會被內部引用覆蓋。修改後引用仍是原 AI 草稿的來源，不宣稱映射到人工新寫的每一句。
未儲存警告优先於一般來源說明。結案回應包含文件上下文，防止來源資訊在操作後消失。
全部使用 React 安全文字渲染，沒有 raw HTML（原始 HTML）或假安全分數。

## M–N. Evaluation（評估）

`backend/evaluation/document_rag_v2_cases.json` 是凍結案例映射。25 案全部取得真實查詢 embedding 與 pgvector 檢索結果；16 案納入正向指標，其餘為未支援／不足案例，不能算一般命中成功。

| 指標 | 實際結果 | 邊界 |
|---|---:|---|
| Relevant Document Hit@5（必要文件命中） | 100% | 16 個正向固定案例 |
| Necessary Section Recall@5（必要章節召回） | 100% | 必要章節去重後分母 |
| MRR@5（平均倒數排名） | 0.96875 | 首個必要來源，截斷於 5 |
| 平均来源文件數 | 4.04 | 25 案，每案 5 個來源 |
| Relevant Chunk Recall（相關切塊召回） | NOT ADJUDICATED（尚未獨立標註） | 不能把章節召回偷換成切塊召回 |
| Source priority correctness（衝突主張優先性） | PARTIAL（部分覆蓋） | 規則／提示詞存在，沒有獨立衝突品質測試成果 |

最新生成結果：EVAL-013 與五個 INSUFF 案成功；EVAL-017、EVAL-002 新控制草稿因 ServerError／HTTP 503 未取得。歷史有一份 EVAL-017 草稿，但引用移除留下逗號，不能冒充修正後成功生成證據。INSUFF-APP 初次引用驗證失敗；後續新執行成功，舊失败保留，不算最初通過。

已取得的五個不足案例沒有新增原生 App、支援清單、部分退款公式、申覆程序或地區清單；完整輸出見實際結果 JSON。這是工程規則檢查，不是外部真人研究。
EVAL-013 草稿「我們將…依規定向承運商提出查詢」仍需嚴格核對 NS-R023 的最新物流事件、公告、地址及承運商查詢時間前提；不因引用存在直接判為完全有據。尚不能給整體無依據承諾為零的宣稱。

新一輪重跑控制案例被安全審查拒絕，理由為失敗案例重試超出不重試授權。未繞過、未換模型。需要使用者明確批准新的控制案例驗收才可再次外送。

## O–P. Regression / external evidence（回歸／外部證據）

- 最新後端完整隔離回歸：221 / 221 PASS。
- 前端呈現／安全：22 / 22；真 Chrome 瀏覽器互動：4 / 4。瀏覽器 API 為隔離模擬，不能稱為真郵件驗收。
- 真 PostgreSQL + 正式 FastAPI 讀回：25 張合成評估工單、草稿綁定 5 個來源、舊 knowledge catalog 在 document 模式回 409。
- 初次讀回未執行 lifespan（啟動流程）而缺既有寄件資料表；按正式啟動流程建立隔離空表後通過。沒有更改產品業務規則。
- PII 三個既有外部邊界 dry-run（乾跑）PASS，zero external requests。新文件安全入口與生成文本遮罩另有單元測試。
- npm lint／build、pip check 已通過；差異格式最後檢查結果見本次交付。
- 不曾實寄 Gmail、結案或修改現有 Windows PostgreSQL。

## Q. Known limitations（已知限制）

尚未完成最終生成驗收、全部品質 rubric（檢查規則）、正式來源切換、真 backend＋browser＋Gemini 全鏈驗收。
目前 PG 內容包含 25 張合成評估工單，不是乾淨 5 張展示 DB。
模型版本、正文與來源以服務約束不可變；有直接資料庫寫入權限者仍能繞過服務，不宣稱防竄改。
沒有 Auth／RBAC、部署安全強化、完整 DLP、監管稽核。個資入口不等於商業機密辨識。
小語料精確搜尋會讀取所有候選；大規模需另做測量，不預先加索引。

## R–S. Allowed / prohibited claims（允許／禁止宣稱）

可宣稱：限定合成企業語料、真 PG 向量持久化、續作與完整後啟用、真查詢檢索、追加來源證據、草稿綁定來源、引用格式檢查與人工覆核介面。
不可宣稱：Phase 11 已通過、正式 cutover、production ready、zero hallucination、enterprise secure、complete DLP、exactly-once Email、SMTP accepted=delivered、citation=factual verification、任意 PDF 支援、評估集以外品質。

## T. Next work（後續）

本次最後一輪受控生成已結束。EVAL-002 外部失敗及 EVAL-013 條件跳躍仍是未通過原因；不再自行重跑或改提示詞。等待使用者決定後續處理，再補齊五個知識不足案例完整 rubric、全鏈展示與來源優先衝突檢查。通過前維持明確模式，不把 legacy 混入文件來源。
學習與排錯入口見 `OWNER_TECHNICAL_GUIDE.md`。沒有 push、history rewrite 或新 checkpoint commit。
