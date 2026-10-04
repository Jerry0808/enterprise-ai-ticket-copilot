# Document RAG v2（文件檢索增強生成）增量資料模型

狀態：Phase 2（第二階段）結構實作；尚未啟用或遷移任何既有資料庫。

## 決策與關係

```text
KnowledgeDocument（特定文件版本）
  └─ KnowledgeChunk（該版本的切塊）
Ticket（既有工單）
  └─ DocumentRetrievalRun（一次檢索批次）
       └─ TicketKnowledgeChunk（批次中的排序與來源證據）
            └─ KnowledgeChunk
```

| 資料表 | 主要欄位 | 約束／用途 |
|---|---|---|
| knowledge_document | UUID、company、document_key、title、document_type、filename、version、effective_date、file_hash、ingested_at、is_active | company + document_key + version 唯一；同一文件的相同檔案雜湊不得重複匯入 |
| knowledge_chunk | UUID、document_id、chunk_index、page_start/end、section_title、content、content_hash、applicability、scope_note、embedding、embedding_model/dimension/task_type、embedded_at | document_id + chunk_index 唯一；頁碼從 1 起算；原文及適用限制保留；沒有向量不表示已完成向量化 |
| document_retrieval_run | UUID、ticket_id、retrieved_at | 每次檢索保留獨立批次；不存工單原文／查詢或 PII 映射 |
| ticket_knowledge_chunk | retrieval_run_id、chunk_id、rank、similarity、source_label | 批次＋切塊主鍵；批次中 rank／source_label 唯一；label 必須為 S + rank |

證據的 ticket_id 由批次關聯取得，不重複保存以免不一致。
company 是文件業務上下文，不構成多租戶隔離或權限控制。
批次不是新工單狀態，也不是生成成功／有據性通過的證明。
未新增文章引用或 API。草稿關聯確切批次的設計留待 Phase 8／9，不得先宣稱可追溯已寄出草稿。

## 向量與測試相容性

保持 gemini-embedding-001、3072 維、RETRIEVAL_DOCUMENT；不改既有配置。
PostgreSQL 使用 vector(3072)，SQLite 使用 JSON 僅供模型與交易測試，不冒充 pgvector 搜尋。
SQLAlchemy 小型型別適配器負責維度、有限數值、非零向量及序列化，不計算檢索。
未新增 Python 套件。未建立 HNSW／IVFFlat 索引。
pgvector 官方文件允許 vector 儲存最多 16,000 維；3072 維不代表適用 vector 的 2,000 維近似索引限制。
來源：https://github.com/pgvector/pgvector#vector-type
本階段只編譯 PostgreSQL DDL；尚未證明本機有 extension 或 psycopg 實際讀寫成功。
PostgreSQL 時間欄位使用 TIMESTAMP WITH TIME ZONE；SQLite 不保留時區資訊，不能用 SQLite 測試宣稱 PG 時區行為已驗證。

## 啟用與資料安全

新模型在 backend/document_rag_models.py；main.py、database.py 不匯入此模組。
模型使用獨立 DocumentRagModel.metadata；即使被匯入，也不會加入正式啟動的 SQLModel.metadata。
跨 metadata 的 ticket 外鍵直接引用既有 Ticket 的欄位，不複製或重新定義 Ticket 表。
匯入不建立 engine、連線或執行 create_all。
禁止為了載入模型而改動正式啟動入口。
SQLite 測試開啟 foreign_keys，確認無效關聯及刪除已引用來源會被拒絕。
不設定 cascade 刪除；版本與切塊應採新增、不覆寫，舊證據保留。
不可變性及單一啟用版本屬後續 ingestion（匯入）交易責任，本階段沒有假裝資料表能阻止所有 UPDATE。

後續啟用前：先確認隔離資料庫、備份、安裝／驗證 vector extension，再用明確新表清單執行 create_all。
create_all 不管理既有結構變更；它不是完整遷移機制。本階段不執行 CREATE EXTENSION 或 CREATE TABLE 於 PostgreSQL。
既有 KnowledgeEntry、TicketKnowledge、Ticket、郵件表與 API 保持不變。

## 六個架構問題

1. 問題：文章知識與最新關聯無法保存文件版本、頁碼與多次檢索的證據。
2. 舊架構限制：只存 ticket_id + knowledge_id，向量只在程序記憶體。
3. 新設計：增量文件／切塊／批次／證據，不替換既有文章路徑。
4. 複雜度：增加版本生命週期、向量型別與批次 ownership（所有權）。
5. 驗證：隔離 SQLite 約束與交易、向量綁定、PostgreSQL DDL、完整回歸；實際 PG 尚待驗證。
6. 回退：不啟用新模組，繼續原文章路徑；未接入前無需刪表或回寫既有資料。

## Phase 2 驗證紀錄（2026-10-03）

- 修改前後端基準：148 / 148 通過。
- 修改後後端完整測試：158 / 158 通過，新增 10 項模型／結構回歸測試。
- 覆蓋：獨立 metadata、匯入無資料庫副作用、舊 create_all 不建新表、文件版本去重、
  切塊外鍵／頁碼／整數序號、檢索批次共存、rank／標籤／相似度約束、
  已引用來源不得刪除、向量維度／有限值／float32 下溢／非零驗證、PG DDL。
- PII 邊界乾跑：分析、嵌入、有據回覆三個邊界通過，沒有外部請求。
- 前端呈現測試：20 / 20 通過；npm run lint、npm run build、pip check 均通過。
- git diff --check 通過；另檢查新增文字檔行尾空白。
- 未連線或修改 PostgreSQL，未改 relay.db，未呼叫 Gemini／Gmail，未修改正式 API 或產品流程。

本階段不宣稱 pgvector 已安裝、PG 向量實際讀寫成功、文件檢索品質改善或草稿已支援切塊引用。
以上為 Phase 2 完成時的驗證快照；當時下一階段為 Phase 3：PDF 文字擷取。
後續階段與目前未接入正式檢索的邊界，請以 [CURRENT_STATE.md](CURRENT_STATE.md) 為準。
