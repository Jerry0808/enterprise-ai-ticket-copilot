# Document RAG Phase 5-1：隔離 PostgreSQL／pgvector 驗收

日期：2026-10-04。這是 infrastructure acceptance，不是 Document RAG 完整驗收。

## Docker stability（引擎穩定性）

重新啟動既有 Docker Desktop，在一般儲存庫擁有者情境使用 desktop-linux。
七次唯讀 engine check 於第 1、11、22、32、43、53、64 秒皆回傳 29.8.1。
前次關閉原因未定，本次沒有重現；不聲稱 WSL、虛擬化或 ACL 故障。
這是短時間穩定性證據，不是長時間 uptime／restart recovery 驗證。

## Isolated infrastructure（隔離基礎設施）

- Container：`ticket-copilot-rag-phase5`
- Volume：`ticket-copilot-rag-phase5-data`，不刪除，保留後續持久化用途。
- Host bind：`127.0.0.1:5433` → container 5432；沒有對外網路 bind。
- Database：`ticket_copilot_rag_phase5`
- Image：`pgvector/pgvector:pg17`
- Image digest：`sha256:ac08538c6f8b9904c33c8224c5e5706dbe760aca29db1d096972b4052c22a75d`
- PostgreSQL：`17.11 (Debian 17.11-1.pgdg12+2)`
- pgvector extension：`0.8.7`

隨機本機驗證密碼只傳給容器與程序環境；不寫入 repo／.env／文件，不輸出 URL 或 docker inspect 的憑證欄位。
Windows 既有 PostgreSQL／5432 沒有修改。不是正式環境 credentials provisioning 設計。

## Live acceptance（真實驗收）

`backend/verify_document_rag_postgres.py` 僅允許 dedicated environment variable 指向上述本機／port／DB。
拒絕 SQLite、其他資料庫、其他主機／埠及額外 connection query overrides；不讀 DATABASE_URL fallback。

通過項目：

1. pg_isready，透過 host port 的 psycopg connection，vector extension。
2. 四張 document metadata 表與獨立 Ticket 表建立；沒有更動 app startup create_all。
3. PostgreSQL catalog 證實 embedding 欄位為 `vector(3072)`。
4. 合成 3072 維向量在 temporary table 真實 commit 後讀回；維度／有限值／所有元素一致。
5. 現有 DocumentEmbedding ORM adapter 真實寫入／expire 後讀回；fixture transaction 最後 rollback。
6. 跨 metadata `document_retrieval_run.ticket_id → ticket.id` constraint 真實存在；不存在 Ticket FK 拒絕（23503）。
7. 文件版本 unique 拒絕（23505）、chunk document FK 拒絕（23503）、negative chunk index 拒絕（23514）。
8. Savepoint 失敗不破壞外層測試；最終 rollback 後 fixture document／chunk 查無資料。

Temporary probe table 隨資料庫連線釋放；沒有留下 application fixture rows。
驗證後再次使用 psql 查詢五張表，每張 count 均為 0；Docker engine 仍回傳 29.8.1，容器持續運行。
沒有 cosine search、RetrievalRun 成功寫入、語料匯入、query／document embedding API、Gmail 或正式資料操作。
Unit tests 只驗證工具 guard／安全錯誤輸出，不冒充 live PostgreSQL evidence。

後端 targeted tests：12 / 12；完整後端回歸：206 / 206；pip check 通過。

## Boundary（完成邊界）

Phase 5-1 PASS。Phase 5-2 corpus import、Phase 5-3 embeddings／resume／activation 尚未驗收。
沒有更動 source policy、模型、前端、Email、正式 workflow 或既有資料庫結構。
尚未驗證容器重啟恢復、長時間穩定性、backup／restore 或 production hardening。
