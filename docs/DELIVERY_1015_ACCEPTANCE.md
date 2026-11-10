# 10/15 增量交付與驗收紀錄

日期：2026-10-08。**程式與離線驗證完成一輪；完整雲端交付尚未完成。**

## 已實作

- 四項跨產業品質評估契約、嚴格 JSON Schema、來源標籤／引文及原句驗證；企業規則來自輸入來源，不硬編碼 NovaShop。
- 原始草稿保存後建立唯一 draft/rule pending 任務；DB claim、有限嘗試、重啟恢復與未知結果不重送策略。
- 三張 additive 表及明確 migration；不改既有 Ticket／Document schema。
- 客服品質提示、主管統計與特定版本證據明細。資料來自後端 DB 查詢，不寫死績效。
- 明確人工模擬發送與收據；Demo mode 阻擋真實郵件入口。
- 公開 Demo 共用存取保護、限定寫入入口、每日呼叫預留限制；不是正式 RBAC。
- Vercel／Render 部署準備、Supabase 3072維可行性與安全操作文件。
- 保留未接線 Step5-2 多模型入口、既有本機 startup／Replay 與所有原本未提交成果。

## 本次實際驗證

| 驗證 | 結果／證據範圍 |
|---|---|
| Backend 完整離線測試 | 270/270 PASS；tests/run_offline.py 阻擋非 loopback socket、不讀本機 .env；新品質與 API 測試包含其中 |
| 原有 frontend 測試 | 53/53 PASS；Chrome 互動及文字／來源契約，API 為攔截合成回應 |
| 新品質 frontend 測試 | 4/4 PASS（單獨重跑）；不阻塞編輯、人工修改非認證、模擬不實寄、stale結果隔離、主管分母／特定版本與空資料 |
| 瀏覽器尺寸 | 品質主管頁1366、1440、800、375無水平溢位；原回歸包含其他產品頁與表單尺寸 |
| lint / production build | PASS；build 包含既有七份 PDF 資產 |
| pip check | PASS，No broken requirements found |
| git diff --check | PASS（CRLF提示不是錯誤） |
| Secret-pattern scan | 明確範圍掃描變更程式／測試／設定與交接文件，無Key／private-key／含密碼DB URL模式命中；不讀.env、不代表完整資安稽核 |
| PostgreSQL corpus 唯讀交易 | PASS：pgvector0.8.7；7文件／7active／12chunks／12embeddings，12筆3072維；cosine自距離0；實際索引沒有ANN |
| PostgreSQL 新表 DDL | 三表＋兩索引在隔離schema交易內成功，UUID／JSON／時區欄位與FK相容；最後ROLLBACK，沒有正式套用 |
| 本機正式 additive migration | 備份成功後，以相同ORM產生的IF NOT EXISTS DDL正式新增三表與兩索引；不alter原表 |
| PostgreSQL 新表資料契約 | 使用既有draft/run驗證FK、draft/rule唯一性、pending→running、原子預留上限（第二次UPDATE 0）；測試資料全部ROLLBACK，三張新表各0筆 |
| PostgreSQL＋Fake evaluator 持久化整合 | 使用者於本機執行 run_postgres_quality.py：7 tests、0 failures、0 errors；涵蓋任務處理函式、去重、失敗隔離、恢復、新草稿版本、預留上限、模擬發送；不代表背景thread／多worker併發／真實模型E2E已驗證 |
| PostgreSQL 測試清理複查 | Agent另行唯讀確認 quality_acceptance_* schema為0；public三張品質／模擬表各0筆；corpus仍7／7／12／12，12筆3072維 |
| 受控真實模型驗收 | TK-0031：Gemini query embedding1次成功、草稿生成1次成功；Azure評估1次RateLimitError／rate_limited失敗，未重試；沒有成功評估結果，模型品質未驗收通過 |
| 真實 SMTP／IMAP | 各0，不作本次雲端功能 |
| 真實雲端 E2E／休眠喚醒 | 未執行，尚未公開部署 |

測試過程的失敗亦保留：初次完整後端驗證暴露新增表加入原Document metadata造成5表不變條件失敗，已分離metadata並270全數通過。瀏覽器發現 /quality 被導向analytics，已修正。整批57項一度為56PASS／1項page.goto在Vite依賴重建時逾時；該品質測試檔獨立重跑4/4PASS。早期並行Vite測試也遇cache衝突，因此採測試檔順序執行；不以此宣稱雲端性能已驗收。

### 2026-10-08 已授權真實呼叫：TK-0031

授權上限與實際SDK嘗試均為 query embedding1、draft generation1、Azure evaluation1；已用完，不得自行重跑或刪除audit。

- Embedding回應耗時800.23ms，usage未提供，Token為null。
- 草稿模型gemini-3.5-flash-lite；SDK耗時1823.01ms；input2835、output130、total2965 Tokens。
- Azure嘗試耗時1908.05ms，SDK RateLimitError（服務回覆限流），安全分類rate_limited；未取得有效評估回應，usage、評估模型與分數皆null。不能推算此次費用，也不能判定是RPM、TPM或配額哪一項。
- Draft `44e3bbaa-260b-431a-8cb1-158636673d57`，run `81a4f5de-a874-4e6b-99a8-2528246b2079`，evaluation `12fbecf3-73a9-4307-bc13-028bdb402abe`。
- Agent以唯讀SQL獨立確認：ticket31仍open、草稿139字、final_response空；該run確實綁ticket31並保存S1–S5；評估failed、attempts1、rate_limited；模擬發送與live delivery皆0。
- Agent用Chrome讀實際服務：TK-0031顯示「評估失敗」、草稿保留可編輯；主管頁13份草稿、完成評估0、失敗1、通過率「尚無可判定資料」。
- major_risk=false只是未完成結果的預設，不是「沒有風險」證據。此案屬Provider限制／評估未完成，不列入品質PASS或FAIL。
- Google SDK AFC warning並未使此次草稿失敗；本次不因此改Prompt、模型或SDK行為。
- 定向任務處理新增離線回歸：13/13品質測試PASS；不把這個局部結果混成完整後端重跑。

Audit保留於 `artifacts/controlled-quality-20261008.json`，不包含憑證；不提交或公開。原固定evaluation cases與gold未修改，TK-0031為另建合成展示工單。

## 需求完成表

| P0 | 狀態 | 還缺什麼 |
|---|---|---|
| 保持工單／RAG主流程 | 完成且通過離線回歸；既有Postgres corpus完整 | 新版本live workflow仍需受控驗收 |
| 通用品質評估 | 已實作，Mock契約通過 | 真實評估器辨識率、誤報與漏報人工審查 |
| 草稿後自動評估 | 已實作，PostgreSQL＋Fake任務保存／處理／恢復／失敗隔離通過 | daemon啟動、真實模型及瀏覽器E2E驗收 |
| 評估PostgreSQL保存 | 本機migration與PostgreSQL＋Fake保存讀回通過 | 真實評估結果及雲端端到端測試 |
| 工作台品質風險 | 已實作，Chrome攔截API驗證通過 | 真實DB／模型結果串接驗收 |
| 主管品質統計 | 已實作，DB查詢與分母測試通過 | 真實保存品質樣本與完整E2E |
| 雲端部署／E2E | 外部阻礙：設定與操作文件已備 | 平台登入、公開授權、資料copy授權、實際部署及測試 |
| 本機備援 | 既有工具保留、Docker／corpus唯讀確認 | 新品質功能不是原Replay的已驗收範圍 |
| 必要測試／Demo資料 | 十個預定契約情境與Mock流程已測 | 不是十個真實評估結果；需低量受控模型驗收 |

## 評估器本身的限制

十個情境驗證程式契約、分數與儲存，不證明 LLM 能自行辨識十種錯誤。模型可以誤判；引文存在只證明可回查，不證明主張成立。若要自動化發送，還需要獨立人工標註、充足風險覆蓋、固定版本重複驗證與營運證據；本版本完全不作自動送出。

主管顯示的是目前規則的草稿樣本，不是全部工單準確率。uncertain不計pass/fail，failed不是0分。問題類型次數以「維度」計，同一草稿可有多個維度問題。

## 變更／安全邊界

未改Embedding模型、3072維、Top-5、排序、正式知識、原生成Prompt商業規則、引用契約或既有live Send責任。新增獨立**評估**Prompt，不取代草稿Prompt。沒有真實模型fallback或SDK自動重試。未修改既有資料內容、未清表、未搬到雲端。啟動已存在的DB容器；先回滾驗證DDL，再備份並正式新增三表。所有合成SQL測試紀錄均回滾，沒有用Mock灌品質統計。

備份：`artifacts/copilot-before-quality-20261008.dump`（267206 bytes，custom pg_dump）；另有容器/tmp副本。不輸出內容、不提供公開下載。`.gitignore` 排除 artifacts/*.dump，不能提交或部署。尚未做還原演練，不能聲稱已驗證備份可恢復。

未 commit、未 push、未公開部署。既有未提交檔案與 artifacts／簡報輸出保留，不納入提交。驗收文件不代表 Phase11 原有 final acceptance 自動通過。

## 下一個安全驗收關卡

1. 本機安全設定應用DB連線，使用已完成三表與既有corpus；不需要再次建立DB或embedding。
2. 已完成真實Postgres＋Fake evaluator的7項保存／領取／統計等整合測試（仍0付費呼叫）；daemon與多worker併發並未因此自動通過。
3. 另批准固定少量生成／評估呼叫及人工gold review；不失敗狂重試。
4. 登入免費平台、批准合成資料搬遷與公開部署；完成匿名拒絕、TLS、Data API隔離、休眠及E2E。

上述關卡尚未完成前，不宣稱全部P0完成、production-ready、零幻覺或免費永久可用。
