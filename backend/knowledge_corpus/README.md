# NovaShop PDF Corpus v1（文件語料第一版）

離線文件製作工具；不是正式 PDF 匯入、切塊或檢索服務。
不改 backend/requirements.txt，不要求後端執行環境安裝文件製作依賴。

## 輸入／輸出

- 唯一政策來源：`../seed_knowledge.py`，以 AST 讀取，不執行模組。
- 文件與適用範圍：`novashop/corpus_spec.json`。
- 預設輸出：專案根目錄 `output/pdf/novashop/`，六份 PDF 及 `manifest.json`。
- 中文 TrueType（字型）必須由使用者指定本機路徑；工具不下載／提交字型。
- 製作依賴：ReportLab（PDF 製作）與 pypdf（文字擷取），使用隔離的文件工具 Python。

Windows PowerShell 在專案根目錄，本機 Codex 文件工具環境：

```powershell
& "$env:USERPROFILE\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" backend/knowledge_corpus/build_novashop_corpus.py --font C:\Windows\Fonts\msjh.ttc
```

其他機器可使用已備妥上述依賴的 Python 及可涵蓋語料的中文 TrueType 字型：

```powershell
python backend/knowledge_corpus/build_novashop_corpus.py --font '<local-font-path>' --output-dir '<new-corpus-directory>'
```

不需 DATABASE_URL、Gemini 金鑰或 Gmail 憑證。不要為此匯入 seed_knowledge 或啟動後端。

## 來源清單

`manifest.json` 保存：

- 合成企業狀態、語料版本、未填有效日期、建置版本。
- 種子／設定／字型 SHA-256（雜湊）與文件工具套件版本。
- 各文件鍵、檔名、標題、類型、PDF 雜湊與實際頁數。
- 30 篇原文、原文雜湊、知識 ID、章節鍵、分類、實際頁碼與適用範圍。

原文冗餘是可審核語料快照，不是另一份手寫政策來源。
後續切塊不得把頁首頁尾／適用說明誤當政策正文，必須保留適用範圍中繼資料。
本文件不宣稱每段都適用 NovaShop 一般客服。

## 重建與安全

ReportLab 固定 PDF 建置時鐘／識別資料；相同輸入、設定、字型及依賴版本產生一致輸出。
相同輸出不覆寫。所有文件先在暫存區產生並完成原文與頁碼驗證，再發布。
既有 PDF 未列在來源清單，或檔案被人工改過，拒絕覆寫。
政策／設定／字型／工具版本更改時須使用新版本及新輸出目錄，不覆寫已驗收版本。
跨依賴版本的 byte-identical（位元組完全一致）結果尚未保證。
六份文件與清單的檔案發布不是資料庫交易；中途磁碟錯誤需重新驗證，不視為已完成。

## 驗證

後端輕量映射／安全測試使用既有 .venv；不需要 PDF 製作套件：

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m unittest discover -s tests
```

文件工具測試在專案根目錄執行（預設 Windows 微軟正黑體，也可用環境變數 NOVASHOP_CORPUS_FONT 指定）：

```powershell
& "$env:USERPROFILE\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" -m unittest discover -s backend/knowledge_corpus/tests
```

除了 pypdf 的逐篇原文／頁碼比對，交付前還必須渲染檢查排版。
未進行真實嵌入／文件檢索，因此沒有新命中率或效率數據。

## Phase 3：逐頁文字擷取

`extract_novashop_corpus.py` 使用 pypdf 讀取已建立的 PDF，驗證來源清單、13 頁與 30 個章節，
輸出完整頁面文字、雜湊與原章節頁碼／位置。它不使用 OCR、不切塊、不寫入資料庫。
所有文件成功才產生 `output/pdf/novashop/extraction.json`；相同結果重跑不覆寫。
空白、加密、損壞、不可擷取或政策正文不符時明確失敗。

```powershell
& "$env:USERPROFILE\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" -B backend/knowledge_corpus/extract_novashop_corpus.py
```

結構與錯誤規則見 `docs/NOVASHOP_PDF_EXTRACTION.md`（相對於專案根目錄）。
既有文件工具測試命令現在也包含實際 pypdf 擷取與失敗案例。

## Phase 4：章節感知切塊

唯一輸入為 Phase 3 的 `extraction.json`，不重新讀取 PDF 或 seed。
使用後端既有 Python 標準函式庫即可，不新增依賴。

```powershell
& .\backend\.venv\Scripts\python.exe -B backend/knowledge_corpus/chunk_novashop_sections.py
```

實際 30 章節長度為 155–217 個非空白字元，因此全部保留完整章節。
超過 400 字才依段落／完整句子拆分，不跨章節合併；重疊僅限拆分章節的完整句子。
輸出 `output/pdf/novashop/chunking-v1/` 下的 `chunks.json`、`length-profile.json` 與 `validation.json`。
相同結果重跑不覆寫，不寫入資料庫或執行嵌入。規則、來源位置及限制見 `docs/NOVASHOP_SECTION_CHUNKING.md`。
