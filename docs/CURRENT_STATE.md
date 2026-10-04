# Current State（目前實作狀態）

2026-10-04，依本機 working tree；不是 main branch 已提交功能清單。
程式碼仍是事實來源。歷史測試通過數不能當作本輪最新執行結果。

## 執行中的正式路徑

```text
React → FastAPI → 工單保存
                     → 本機 PII 遮罩 → Gemini 分析
                     → Article-level RAG → 有據 AI 草稿
                     → 人工審核／修改 → 人工寄送 → SMTP 接受 → 結案
```

- `backend/main.py` 呼叫 `services/ticket_ai_workflow_service.py` 協調部分進度。
- `services/semantic_retrieval_service.py`：KnowledgeEntry → Gemini embedding
  → process-local cache → Python cosine similarity → global Top-3。
- TicketKnowledge 保存文章關聯；回覆使用關聯知識，不提供逐句引用。
- PostgreSQL 或 SQLite 由環境設定選擇；SQLite 用於回歸測試。
- Gmail IMAP 唯讀收件；Gmail SMTP 寄件必須由人員操作。
- SMTP accepted 不等於 delivered，沒有 exactly-once 保證。
- `docs/CORRECTNESS_RELIABILITY_HARDENING.md` 的 P1-1～P1-5 已完成：
  收件窗口飢餓、誠實來源標記、結案後 AI 寫入保護、獨立選取狀態、SMTP 不確定結果。
  未儲存草稿與不確定寄送的重寄暫停仍只有工作階段保護。

## Document RAG：已完成的離線部分

Phase 4.5 已依使用者批准的限定範圍重組 canonical corpus：7 份文件、11 頁、12 個完整章節／chunks。
正文唯一來源為 `backend/knowledge_corpus/novashop/canonical_documents.json`；Registry 只索引正文。
30 舊篇分類為 16 遷移、6 情境調整、8 歷史；沒有新增 App、支援版本表、部分退款公式、申覆或地區清單。
舊六份 PDF 是歷史快照，不是第二套 active 官方來源；正式 Document Retrieval 仍未啟用。
詳見 `docs/CANONICAL_KNOWLEDGE_PHASE4_5.md`。下表 Phase 1–4 數量描述的是歷史階段。

| 階段 | 已有成果 | 不代表什麼 |
|---|---|---|
| Phase 1 | NovaShop 業務上下文、6 份合成 PDF、13 頁、30 知識章節 | 不是任意企業 PDF 接收服務 |
| Phase 2 | 獨立 metadata 的文件／chunk／檢索證據模型與型別測試 | 未安裝 pgvector、未建表／遷移既有資料庫 |
| Phase 3 | deterministic 逐頁 extraction.json、頁碼與 hash 來源驗證 | 沒有 OCR |
| Phase 4 | extraction.json → section-aware chunks.json、coverage 驗證 | 沒有 embedding／資料庫匯入／線上檢索 |

語料實際為 30 sections → 30 chunks，不為追求數量任意細切。
`backend/document_rag_models.py` 不接入既有 `database.py` 的 create_all。
schema 文件描述的是可選模型，不是已啟用 PostgreSQL persistence。

**尚無：pgvector persistence、document retrieval、RetrievalRun 寫入、Citation。**
Phase 5-1 已做環境檢查：Docker 啟動後引擎無法保持可用，後續 named pipe 連線失敗，退出原因未確認。
尚未建立容器／DB、匯入語料或呼叫 Gemini；沒有 PostgreSQL／pgvector 驗收證據。
詳見 `CANONICAL_KNOWLEDGE_PHASE4_5.md` 的實際驗收與阻擋紀錄。

## Pre-Phase-5：文件外送 contract（契約）

唯一準備介面：`services/document_ai_safety_service.py::prepare_document_for_external_ai`。

- 輸入：完整最終外送字串，包括未來若加入的 title／section prefix；非空白文字。
- 重用既有本機 `PiiRedactionService.redact_text`；原始 corpus／KnowledgeChunk 不改寫。
- 輸出：`PreparedDocumentAiInput.outbound_text`（獨立遮罩副本）。
- metadata 僅含 policy version、redacted entity count、allowlisted entity types、外送副本 SHA-256。
- 不回傳 mapping，不進行任何 rehydration；物件 repr 不包含文本。
- 處理／結果驗證失敗：固定安全 DocumentAiSafetyError，無 raw fallback；不紀錄文字或底層例外。
- 不做外部呼叫。Phase 5 必須先取得成功結果，且只能傳送 outbound_text；不得安全處理後再拼接未檢查文字。

覆蓋：email、台灣手機、checksum-valid 台灣身分證、Luhn-valid 信用卡。
**不是完整 DLP 或商業機密分類。** 姓名、地址、密碼、API key、OTP、未知格式與公司機密不在目前辨識保證內。
實際企業文件仍需要內容授權與機密性人工審查；沒有偵測到 PII 不代表可公開或完全安全。
此新介面尚未替換現有 Article RAG 的知識文本入口，不能宣稱所有歷史 AI 路徑已受它保護。

沒有找到可辨識個資只表示本機遮罩處理成功，不是文件可外送的企業授權判定。

## 共用 embedding output contract（向量輸出契約）

`services/embedding_validation.py::validate_embedding_vector`：
預設 3072 維，僅 list／tuple 的 int／float，拒絕 bool、字串、NaN、±Infinity、全零與錯誤維度。
回傳新 float list，不正規化、不改排名。
Article provider response 與 DocumentEmbedding 儲存適配器共用核心。
文件適配器另保留 float32 範圍及量化後非零檢查；沒有 DB schema 變更。
這只驗證數值，不證明語意品質或輸入的機密安全。

## 未實作與歷史文件

- Authentication、RBAC、正式 production deployment 均未實作。
- 沒有新增 queue、Docker、ANN index、Hybrid Search 或 Reranking。
- `ARCHITECTURE.md`、`TECH_EXPLAINER.md`、`DEMO_SCRIPT.md` 已標 Historical / Superseded；保留歷史，不作現況依據。
- Phase 1–4 文件是各階段成果記錄；`backend/DEMO_DATASET.md` 仍描述可用種子工具，無需封存。

## Phase 5 尚需先決條件

使用者已批准自主 Phase 5–11；仍須先在隔離 PostgreSQL 驗證 pgvector extension、權限、跨 metadata FK、vector(3072) 真實讀寫。
前次查核未找到可用 vector extension，也沒有建立隔離 DB 的權限；本輪未重查或修復，不能聲稱已解除。
尚須整合版本啟用／冪等匯入／embedding input hash 與 resume；這些不屬本輪完成項目。

## 本輪驗證快照：Pre-Phase-5 Closeout

- 後端完整隔離回歸：197 / 197；新增文件安全 6 項、共用向量驗證 4 項。
- 前端呈現／安全回歸：21 / 21；實際瀏覽器互動回歸：3 / 3。
  瀏覽器使用真實 App 與隔離模擬 API，不是 Gmail／PostgreSQL 整合驗證。
- 既有 PII 三個外部邊界乾跑通過；沒有 Gemini 外部請求。
- npm lint、npm build、pip check、git diff --check 通過。
- 30 個離線 chunks 通過新文件安全入口，輸出與來源逐字相同，來源檔案位元組未變。
- 不變更 P1-1～P1-5、前端、資料庫結構、提示詞、檢索排名或郵件工作流程。
- 未進入 Phase 5；尚無真 PostgreSQL／pgvector integration 驗收結果。
