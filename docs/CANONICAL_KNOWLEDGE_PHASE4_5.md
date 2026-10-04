# Canonical Knowledge Phase 4.5（正式知識遷移）

業務決策：2026-10-04，使用者批准 Option A（限定正式語料範圍）。
以下是合成 NovaShop corpus，不是真實企業核准或法律政策。正式產品路徑尚未切換。

## 單一來源與責任

`backend/knowledge_corpus/novashop/canonical_documents.json` 是唯一文件正文來源。
生成的版本化 PDF 是相同正文的文件表示；頁面擷取驗證忽略排版空白，不忽略標點或任何政策字元。
Registry 只保存 paragraph JSON pointer／hash／owner／version，不保存另一份不同的政策文字。
condition／exception／allowed action／prohibited action references 均指向完整規則段落，保留上下文；不將不存在的行動或例外猜成結構化規則。
這是索引，不是可執行的資格或退款決策引擎。

來源優先序：Authoritative Policy > Internal SOP > Derived Guidance。
SOP 可逐字重述政策限制，但不得創造新的限制／金額／期限；衍生指引不能覆蓋政策。
未來檢索不能僅因權威層級而加入不相關的文件。

```text
Owner-approved limited scope
  → canonical_documents.json (唯一正文)
  → versioned PDFs + manifest
  → strict pypdf extraction + page-local source spans
  → extraction.json ONLY
  → existing paragraph/sentence chunking core
  → chunks.json + profile + exact core-span validation
  → Phase 5 persistence (尚未完成)
```

## 遷移分類與正式文件

30 篇全部有分類：16 MIGRATE、6 MIGRATE_WITH_REFRAMING、8 LEGACY_ONLY。
原有五項未定義範圍及 SaaS 計費留在歷史；另將 KB-GEN-002、KB-OTH-001 降級為歷史，避免把顧問轉交與合作窗口改成另一個未批准結果。
這不是刪除舊種子或評估資料；新管線不從 seed 動態重建正式政策。

| 文件 | 類型 | 責任 |
|---|---|---|
| 付款與帳務政策 | Policy | 付款、驗證資訊與處理結果的限制 |
| 退款政策 | Policy | 人工資格確認、原付款方式、通常 5–10 工作天及不可保證事項 |
| 訂單履行與配送政策 | Policy | 預估日期、改址、補寄與調查前的承諾限制 |
| 帳號與安全政策 | Policy | 驗證祕密、帳號變更與安全結果限制 |
| 網站技術支援政策 | Policy | 基本排查、資料與必要防護限制；不是支援版本清單 |
| 客服標準作業程序 | SOP | 六個跨文章主題章節；保留條件／步驟／後果與高風險界線 |
| 客服服務指引 | Guidance | 明確知識不足、人工審核及來源優先序；不新增服務 |

當前 artifact：`output/pdf/novashop-canonical-v2.0.0-accepted/`。
實際 7 份文件、11 頁、12 sections、12 chunks、51 規則段落索引。
數量不是品質目標；沒有無意義填充。舊 `output/pdf/novashop/` 保留歷史。

## Extraction / chunking contract（擷取／切塊契約）

重用既有 `extract_pdf` 的 strict pypdf failure handling：損壞／空白／加密／不可擷取頁面明確失敗，不使用 OCR。
新 adapter 處理段落及跨頁 section；每頁保留原文與 hash，每個 section 保存 page-local start/end 與 assembled-body offsets。
只排除明確匹配的頁尾；若原文非連續來源 slice 或正文有一字差異就拒絕。
Policy／SOP／Guidance 均有 section key，不使用 KB ID 作新章節身分。

長度統計：min 112、median 342、p90 769.5、max 924 非空白字元。
split threshold 1000、完整句子 overlap 上限 120；目前全部 section 保留完整，沒有 overlap。
不是要求小 section 填滿 1000 字。未來較長 section 才由既有 paragraph/sentence core 切分，不跨章節合併。
Core spans 完整分割來源 body，overlap 不列為 coverage；每個 chunk 都是原文 slice，沒有摘要改寫。
Shipping handling 與 Service governance 在 PDF 中跨頁，仍是可還原的完整 section。

重新建立（backend 目錄，文件工具 Python 須有 ReportLab/pypdf）：

```powershell
python -B -m knowledge_corpus.canonical_pipeline --font C:/Windows/Fonts/msjh.ttc
python -B -m knowledge_corpus.canonical_pipeline --extraction ../output/pdf/novashop-canonical-v2.0.0-accepted/extraction.json
```

相同輸入重跑不改位元組；已有不同 artifact 拒絕覆寫，需明確新版本／目錄。
`.gitattributes` 僅將新 canonical JSON 固定為 LF、PDF 固定為 binary，避免 Windows checkout 的 CRLF 轉換破壞來源 hash；不修改歷史語料的行尾。
三個原子發布 JSON 在儲存庫擁有者／Git 的同一執行情境重新建立，SHA-256 與沙箱產物完全一致；沒有修改任何 Windows ACL。

## Evaluation v2（第二版評估）

`backend/evaluation/document_rag_v2_cases.json`：20 個舊情境的重新映射 + 5 個明確知識不足案例。
每案有必要 document／section／rule、可選 secondary sources 與 legacy mapping。
原生 App、最低版本、部分退款公式、申覆與服務地區皆測不虛構政策／金額／時間／流程、保留條件及人工審核界線。
來源不足案例不放進正向 retrieval hit 的分母；仍須另行驗收安全回覆。
Document hit 不等於 section/chunk 命中；section recall 不冒充 chunk recall。
Phase 11 前尚未執行新檢索／Gemini 品質評估，沒有新準確率數字。

## 驗證邊界

新增核心契約測試及真 PDF 建置／跨頁／重建／來源竄改測試。全部 11 頁已渲染檢視，修正章節標題孤立在頁尾的問題。
完整回歸結果另於本輪完成報告列出，不沿用舊 Article RAG 指標。
此階段不變更 production prompt／retrieval／DB／frontend／email／workflow。
正式切換與 draft-source immutable association 仍需後續階段驗收。

## 本輪 acceptance（驗收）結果

Phase 4.5 PASS（離線語料與映射契約）；不代表 Document RAG E2E 通過。
- Backend full regression：204 / 204；新增核心契約 7 項。
- 文件工具整合：16 / 16，包含新增 canonical PDF 測試 3 項。
- Frontend：21 呈現／安全 + 3 真瀏覽器互動通過；API 為模擬，不是真 Gmail／資料庫驗收。
- PII 三個既有 Gemini 邊界 dry-run 通過，zero external requests。
- npm lint、npm build、pip check、git diff --check 通過。
- PDF、extraction、chunks 的相同輸入位元組重建與跨頁來源驗證通過。
- 新 retrieval／generation 品質數字：NOT EXECUTED。

以下為前次查核的歷史阻擋紀錄，已由 `DOCUMENT_RAG_PHASE5_1_ACCEPTANCE.md` 的重新驗證解除；不刪除原始觀察。

Phase 5-1 prerequisite BLOCKED（歷史）：一般 Windows 使用者情境找到 Docker Desktop 4.93.0 / Docker 29.8.1。
啟動既有安裝後曾讀到 Linux server 29.8.1，後續引擎程序已不在，named pipe `dockerDesktopLinuxEngine` 消失。
退出原因尚未確認；不推論成缺少虛擬化功能或權限問題，不修改系統設定。
尚未拉取 pgvector image、建立容器／volume／DB、安裝 extension 或驗證 vector(3072)。
沒有 PostgreSQL／pgvector 成功證據，因此停止，不做 SQLite 替代、corpus ingestion 或 Gemini 呼叫。
需先讓既有 Docker 引擎在一般使用者情境保持可用，再續接 Phase 5-1；Phase 5–11 尚未完成。
