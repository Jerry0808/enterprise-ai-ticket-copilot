# NovaShop PDF Text Extraction v1（PDF 文字擷取第一版）

Phase 3（第三階段）僅讀取既有六份 PDF，驗證 13 頁、30 個原知識章節。
不是通用 PDF 匯入器；不修改 PDF、種子、資料模型或正式工作流程。

## 執行方式

在專案根目錄，以已具備 pypdf 的文件工具 Python 執行：

```powershell
& "$env:USERPROFILE\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" -B backend/knowledge_corpus/extract_novashop_corpus.py
```

預設讀取 `output/pdf/novashop/manifest.json` 及六份 PDF，輸出同目錄 `extraction.json`。
可使用 `--corpus-dir` 選取完整副本，`--output` 指定新的結果檔案。
無需字型、ReportLab、API 金鑰、DATABASE_URL 或 Gmail 憑證。
本輪沿用隔離的文件工具環境，沒有安裝套件或更改後端 requirements。

## Extraction Schema（擷取結果結構）

| 層級 | 欄位 | 語意 |
|---|---|---|
| 語料 | schema_version、company、corpus_version | novashop_pdf_extraction_v1、NovaShop、既有語料版本 |
| 語料 | manifest_sha256、canonical_source_sha256、spec_sha256 | 來源清單、原知識種子、文件設定的 SHA-256 |
| 語料 | extractor | pypdf 版本、plain 擷取模式、strict=True |
| 語料 | document_count、page_count、section_count | 必須為 6、13、30，未達成不得交付部分結果 |
| 文件 | document_key、filename、title、document_type、version、file_sha256、page_count | 文件來源身分、原始 PDF 雜湊與實際頁數 |
| 頁面 | page_number、text、text_sha256 | 從 1 起算的實際頁碼；pypdf 回傳的完整文字與 UTF-8 雜湊 |
| 章節來源 | knowledge_id、section_key、title、category、page_start、page_end | 原知識來源與已核對頁碼，不是 chunk 或 citation |
| 章節來源 | body_start_offset、body_end_offset | 正文在該頁 text 的 Python Unicode 字元索引，左含右不含；不是 UTF-8 位元組位置 |
| 章節來源 | canonical_content_sha256、extracted_body_sha256、normalized_content_sha256 | 原知識、擷取正文、只移除空白後正文的不同雜湊 |
| 章節來源 | applicability、scope_note | 原有適用範圍提醒，不改成客戶政策正文 |

頁面 text 完整保留換行、頁首頁尾及適用說明，不在此階段清洗或切塊。
來源 offset 只用於核對原文與頁碼，不建立新的檢索單位，也不表示逐句引用。
原文與擷取正文雜湊可能因排版換行不同；不因此將政策誤判為改寫。
只忽略 Unicode 空白進行正文比對，不轉換標點、字形、數字或條件詞。
結果不包含執行時間戳、絕對機器路徑或隨機 ID；相同來源／pypdf 版本的重跑結果應完全一致。
不保證跨 pypdf 版本的文字排序或位元組相同。

## 來源與政策驗證

1. 用 AST 讀取目前 30 篇知識字面值；不匯入／執行種子程式。
2. 驗證 manifest 中的來源／設定雜湊、六份文件身分、章節原文、分類及適用說明。
3. 驗證每份 PDF 的完整檔案雜湊，不把被替換的檔案當成原語料。
4. pypdf 以 strict 模式逐頁擷取；不呼叫 OCR 或自行另行修復／解密。
5. 核對每頁文件鍵、版本與印刷頁碼；每個章節標記僅能出現一次。
6. 對標記後的完整政策正文做相等比對，不只檢查原文是否為某段的子字串。
7. 核對 manifest 頁碼與實際所在頁，保存正文 offset 及三種文字雜湊。

來源清單與雜湊提供可追溯性，不是數位簽章，也不是政策適用性或有據性認證。
此版本針對已核准的 NovaShop 語料版面；章節跨頁或版面改變時明確拒絕，不猜測合併方式。

## Failure Handling（失敗處理）

| 情境 | 安全錯誤類型 |
|---|---|
| 空檔、無頁 PDF | empty_pdf、zero_page_pdf |
| 加密 PDF，包括空密碼 | encrypted_pdf，不嘗試解密 |
| 非 PDF、結構損壞／截斷 | invalid_pdf_structure |
| 空白頁、純影像頁、沒有可擷取文字 | empty_or_unextractable_page |
| 頁面擷取拋出例外 | page_extraction_failed |
| 擷取文字含替代字元或 NUL | invalid_extracted_characters |
| 文件、原種子或設定被替換 | pdf_source_hash_mismatch、canonical_source_hash_mismatch |
| 頁碼、標題／分類／適用說明、政策正文不符 | section_page_mismatch、section_metadata_mismatch、policy_text_mismatch |
| 缺失、重複、額外章節 | missing_canonical_section、unexpected_or_duplicate_section |
| 六份／13 頁驗證不符 | document_count_mismatch、page_count_mismatch |
| 清單損壞、無法讀檔 | manifest_invalid、source_read_failed |
| 既有輸出與新結果不同 | existing_output_differs，保留既有檔案 |

整份語料驗證完成後才發布結果；失敗不寫入部分結果、不覆寫既有結果。
同一結果重跑不改檔案修改時間。首次發布使用同目錄暫存檔及原子硬連結，避免覆蓋並行建立者。
若檔案系統不支援硬連結，明確失敗，不退回不安全覆寫。
終端僅輸出計數／錯誤類型／頁碼，不傾印 PDF 文字、清單內容或例外堆疊。

## 明確不做

不做 OCR、Chunking、Embedding、pgvector、資料庫寫入、Retrieval、Citation、Prompt 或 Frontend 修改。
不呼叫 Gemini／Gmail，不寄信、不結案、不修改正式工作流程。
後續 Phase 4 必須另行批准；本文件不表示已開始切塊。

## 實際驗證紀錄（2026-10-03）

| 檢查 | 結果 |
|---|---|
| 實際文件／頁面／原知識章節 | 6 / 13 / 30，全部核對成功 |
| 政策正文 | 30 / 30 只忽略排版空白後完全相等，無非空白字元差異 |
| 原文／擷取正文原始雜湊 | 0 / 30 完全相同，原因為排版空白；輸出保留原始擷取文字及不同雜湊 |
| 擷取結果 | extraction.json，UTF-8，52,337 bytes，pypdf 6.10.0 |
| 可重複性 | 實際語料擷取兩次序列化位元組一致；相同輸出重跑不修改檔案時間 |
| 後端基準／完整回歸 | 158 / 158 → 164 / 164，新增 6 項來源契約測試 |
| 文件工具完整測試 | 13 / 13，包含既有 4 項及新增 9 項 pypdf 擷取測試 |
| 前端呈現測試 | 20 / 20 |
| npm run lint／npm run build／pip check | 全部通過 |
| PII 邊界乾跑 | 分析／嵌入／有據回覆全部通過，零外部請求 |
| git diff --check | 通過；新增檔案另查行尾空白 |
| 六份 PDF／manifest／本機 SQLite | 前後 SHA-256 相同 |

失敗測試涵蓋空檔、無頁、損壞 PDF、空密碼／有密碼加密 PDF、空白／純影像頁、
擷取例外、替代字元／NUL、政策條件／退款天數變更、額外承諾、錯誤頁碼、缺失／重複來源、
最後一份文件失敗不發布部分結果、既有輸出保護及重跑一致性。
文字比對不是政策適用性審核或語意正確性認證；沒有新增文件檢索／有據回覆品質數據。

Git 的既有 tracked diff 為空；本輪新增檔案與修改的工具 README 目前尚未追蹤，
不能以空白 git diff 宣稱本輪沒有修改。既有未追蹤工作完整保留，未 staging／commit／push。
