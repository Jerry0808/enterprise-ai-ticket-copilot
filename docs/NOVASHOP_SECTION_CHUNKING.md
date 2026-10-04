# Phase 4：NovaShop 章節感知切塊

## 邊界與輸入

`backend/knowledge_corpus/chunk_novashop_sections.py` 是離線標準函式庫工具。
唯一正式輸入為 Phase 3 的 `output/pdf/novashop/extraction.json`。
不讀 PDF、manifest、seed、模型、資料庫或正式服務；不使用 OCR。
PDF 與 KnowledgeEntry 的來源驗證沿用 Phase 3 的雜湊鏈，本階段只驗證快照的內部一致性，
不是重新驗證 PDF，也不是對快照提供數位簽章或來源真實性認證。

## 先量測，再選擇門檻

30 個章節、6 份文件、13 頁。長度單位是非空白 Unicode 字元，不是 token（模型詞元）。

| 指標 | 實際值 |
|---|---:|
| 最短 / 中位數 / 最長 | 155 / 172.5 / 217 |
| 第 90 / 95 百分位 | 189.1 / 203.2 |
| ≤200 字 / 201–400 字 / >400 字 | 28 / 2 / 0 |
| 每章段落 / 完整句數 | 1 / 4–7 |

每章的完整明細保存在 `length-profile.json`。
選擇固定 400 字的 split threshold（拆分門檻），約為目前最長章節的 1.84 倍；
這是一個保守的初始工程決策，不是經檢索評估證明的最佳大小。
目前短政策已包含適用條件與處理步驟，不補齊 800–1200 字，不跨章節合併。
語料更新時重新檢視分布；若改演算法或配置，必須提升 chunking version（切塊版本）。

## 切塊規則

1. 章節 ≤400 字：整章一塊，不重疊。
2. 過長章節：先保留段落。真正空行是段落邊界，PDF 換行不是段落邊界。
3. 過長段落：依句末標點與閉合引號拆分，再以完整單位組合，不從句子中間硬切。
4. 單一句子仍過長，或尾段沒有句末標點：完整保留並標示超長原子單位，不犧牲文字完整性。
5. 只有拆分章節的後續塊可加入前文：最多 120 個非空白字元，以連續完整句子為單位。
   若完整句子放不下或前文未形成完整句子，省略重疊，不剪半句湊字數。
6. 不改字、不正規化輸出、不改寫政策；空白與標點均保留原始擷取結果。

目前實際結果：30 個章節 →30 個切塊，拆分 0、重疊 0、超長原子單位 0。
長章節路徑由合成測試驗證，不代表已經完成文件檢索品質評估。

## Extraction → Chunk schema（擷取至切塊資料結構）

輸出根節點包含 schema/version、輸入檔 SHA-256、來源清單／種子／設定雜湊、固定配置、文件／頁／章節／塊數。
每個 chunk（切塊）保存：

- 文件：company、document_key/title/type、filename、version、pdf_sha256。
- 章節：knowledge_id、section_key/title、category、applicability、scope_note、原 KnowledgeEntry 正文雜湊。
- 頁：page_start/end、source_page_sha256；目前 Phase 3 的章節均為單頁，跨頁章節明確拒絕，不能默默猜測。
- 位置：source_start/end、core_start/end 相對章節正文；source_page_start/end_offset、core_page_start/end_offset 相對完整頁文字。
- 文字：content、content_sha256、core_sha256、section_body_sha256、normalized_content_sha256、長度與拆分標記。
- 識別：chunking_version、section_chunk_index、deterministic chunk_id（確定性切塊識別碼）。

所有 offset（位置）均為 Python Unicode 字元索引，0-based、左閉右開；不是 UTF-8 位元組、UTF-16 索引或 PDF 座標。
source span（來源區段）含重疊；core span（核心區段）不含重疊。
塊識別碼涵蓋版本、輸入檔雜湊、文件版本、章節、區段與正文雜湊；輸入檔位元組改變會改變識別碼。

## 覆蓋驗證與失敗處理

逐章驗證核心區段從 0 到正文末尾連續、無缺口、無重疊；串接後必須逐字等於來源正文且 SHA-256 相同。
每個 content 必須直接等於來源區段切片，正文與核心雜湊須一致。
禁止藉由重疊重複文字假裝完整覆蓋。`validation.json` 保存逐章覆蓋字元數與來源／重組雜湊。

錯誤快照、重複 JSON key、章節 ID 重複、錯誤頁碼／位置、來源正文重疊或雜湊不符均明確失敗；
先完成所有驗證才發布輸出。既有不同結果拒絕覆寫；相同結果不改檔案修改時間。
輸出使用固定排序、UTF-8、LF，沒有隨機值或執行時鐘。
三個檔案的發布不是原子交易：磁碟錯誤可能留下部分已驗證檔案，必須重跑確認全部完成。
CLI（命令列）僅輸出安全結果與錯誤類別，不傾印來源全文。

## 執行與產物

在專案根目錄：

```powershell
& .\backend\.venv\Scripts\python.exe -B backend/knowledge_corpus/chunk_novashop_sections.py
```

預設產物位於 `output/pdf/novashop/chunking-v1/`：

- `chunks.json`：確定性切塊與來源中繼資料。
- `length-profile.json`：30 章節長度分布。
- `validation.json`：逐章核心覆蓋證據。

來源不同時使用新版本／新輸出目錄，不覆寫已驗收資料。
本階段不建立 Embedding、pgvector、DB insert、Retrieval、Citation、Prompt 或 UI。
標點式句界不等於完整語言理解；特殊縮寫或缺失標點可能形成較大原子單位。
相同 snapshot 與切塊版本保證重跑一致，不宣稱所有未來語料的語意邊界都已驗證。
