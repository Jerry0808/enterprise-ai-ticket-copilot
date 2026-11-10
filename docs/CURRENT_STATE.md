# Current State（目前實作狀態）

## 2026-10-08：10/15 品質管理增量（最新）

依新的 Master Implementation 授權新增通用品質評估、DB任務與保存結構、客服風險提示、主管品質頁、明確模擬發送及雲端準備；既有未提交成果保留。這是新一輪增量，不代表下方歷史freeze紀錄或Phase11驗收自動改成通過。

- Backend 270/270離線PASS；原frontend53/53＋新品質Chrome4/4分別PASS；lint/build/pip check/diff check PASS。
- 本機Docker與既有7文件／7active／12chunks／12個3072維向量、pgvector0.8.7 exact cosine已唯讀確認。
- 新三表DDL先在PostgreSQL隔離schema交易內驗證並ROLLBACK；本機備份後已正式新增三表。唯一性／狀態／預留計數實際SQL測試資料全部回滾，新表仍空，品質功能預設關閉。
- 後續已授權TK-0031受控實測：Gemini embedding1＋draft1成功；Azure evaluation1回RateLimitError，failed／rate_limited，未重試。草稿與5段本次來源保存，工單仍open，SMTP／IMAP／模擬發送各0。未公開部署、未搬到雲端、未commit/push。
- Chrome實際確認TK-0031評估失敗仍可編輯；主管頁13草稿、完成0、失敗1、無可判定通過率。不把provider失敗算作回答品質FAIL或PASS，授權三次已用完。
- 使用者實際執行PostgreSQL＋Fake evaluator整合7/7PASS；Agent確認測試schema已清理、正式品質表仍空。真實評估品質、背景thread／多worker併發及雲端E2E仍未驗證，不能稱全部P0交付完成。

以 [交付驗收](DELIVERY_1015_ACCEPTANCE.md)、[系統設計](DELIVERY_1015_DESIGN.md)、[評估規格](QUALITY_EVALUATION_SPEC.md)、[部署手冊](DEPLOYMENT_1015.md)、[Demo腳本](DEMO_1015_QUALITY.md) 為本輪交接。

2026-10-04，依本機 working tree；不是 main branch 已提交功能清單。
程式碼仍是事實來源。歷史測試通過數不能當作本輪最新執行結果。

## 最新開發收尾結果

### FINAL PRODUCT UX POLISH（最終產品體驗收斂，最新）

五個介面完成受控細修後 CODE FREEZE（程式凍結）。本輪只修改前端、前端測試及三份交接文件。

- 儀表板：客服營運總覽／需要人工處理，維持既有狀態統計與排序，不暗示個人分派、不強調預設優先度。
- 工單：只簡化草稿核對說明；既有原文、來源／內部引用、草稿來源、未儲存保護、唯讀結案與寄送不確定保護不變。
- 建立工單：姓名／Email 選填，來源／主旨／訊息必填；語意分組與固定操作列。唯一請求為建立工單，然後開啟結果；已移除前端建立後隱含 AI orchestration（流程觸發），後端 AI／RAG 服務與 API 不變。
- 知識庫：精簡頁首與文件列；版本限制放在可展開說明。仍是七文件／十二章節的唯讀展示版本，不假裝為即時 DB 啟用清單。
- 統計：只改呈現；單一日期／通路用摘要，零值不畫空圖。回覆來源需已結案且有最終回覆；文件數仍按工單／版本去重，不等於檢索歷史或品質。
- 基線 38／38，完成後 43／43（29 項呈現／資料＋14 項 Chrome 互動）；lint（程式檢查）、build（建置）、差異檢查通過。五介面逐張看過 1366×768／1440×900 截圖，六尺寸及必要保護互動通過。
- 本輪沒有執行即時後端，因此未重新驗證 PostgreSQL 資料。Chrome 使用攔截的合成回應、既有 25 案文字及 EVAL-017 原稿／來源重播；沒有外部 AI、真實建立工單、資料庫寫入或 Email 操作。後端測試未重跑，不引用歷史數字冒充新驗證。
- 沒有 Prompt、語料、RAG、資料模型、Email 或預設模式變更。Phase 11 final acceptance（最終驗收）仍未通過；Legacy 預設與明確回復路徑不變。

細部使用者交接、設計自評與證據限制見 `PRESENTATION_HANDOFF.md` 最新段落。下方各輪結果為歷史，不代表本輪即時整合驗證。

### FINAL PRODUCT UI/UX CONSOLIDATION（最終產品介面總收斂，2026-10-04）

主導覽為儀表板／工單工作台／知識庫／統計。完成本輪後 CODE FREEZE（程式凍結），仍維持既有驗收限制，不切換預設 RAG 模式。

- 儀表板：依未結案、已有草稿與建立日期顯示工作入口；沒有「高優先待處理」主故事，也沒有推測今日完成。
- 工作台：保留原文 → 草稿 → 按需核對來源 → 人工決定；移除工作階段備註及主視覺中的預設 Medium。草稿來源、未儲存保護、唯讀結案與 SMTP 不確定保護不變。
- 知識庫：唯讀 `canonical_documents.json`＋已接受 manifest＋PDF；七文件／十二章節為快照計數，不是 DB 啟用狀態。沒有新增文件目錄 API；不複製或改寫正式規則。工單保存證據仍是草稿依據。
- 統計：只聚合目前載入已保存資料；已結案且有回覆才計來源旗標，同工單／文件／版本去重。不統計歷次 RetrievalRun，不推測知識缺口、不宣稱 AI 品質或真實成效。
- 本機唯讀確認資料為 25 張合成評估案件、7 份 AI 草稿、0 張結案；不增加、修改或污染評估資料。本輪沒有另建合成營運資料集。
- 新增 6 項資料／呈現測試與 4 項 Chrome 互動測試；本輪前端共 38／38。實際本機四頁在 1366×768 與 1440×900 渲染檢查；六尺寸（含 800／375）與失敗／空白狀態由攔截 API 的瀏覽器測試驗證。
- 沒有後端、Prompt、RAG、語料、資料庫、Email 或預設模式修改；沒有真實 AI／郵件呼叫。Phase 11 final acceptance 仍未通過。

本輪下方較早的 UI refinement 段落為前次介面收斂紀錄，非新的模式切換或驗收證據。

### UI refinement closeout（介面收斂收尾，2026-10-04）

本輪唯一重新開啟的前端修改窗口：閱讀順序為「客戶問題 → 可編輯回覆 → 按需展開的參考來源」。
AI 案件摘要為次要輔助，有資料才顯示；主要狀態只表達知識、草稿及人工處理。
來源與內部引用預設收合，來源捷徑與引用標記可展開／聚焦。內部引用不混入客戶回覆。
窄螢幕的工單列表改為切換檢視；保留搜尋不換案、未儲存保護、來源語意、唯讀結案與寄送不確定保護。
無後端、提示詞、資料庫、語料、模式預設或 API 呼叫行為修改。

目前正式狀態仍是 **TIME-BOXED DEVELOPMENT FREEZE WITH KNOWN EVALUATION LIMITATIONS**。
Document RAG V2 實作完成，但 Phase 11 最終驗收未通過；`RAG_MODE=legacy` 仍為預設。
文件模式需明確選擇，Legacy 保留回復用途。以下「不提交／工作樹修正」描述屬較早收尾歷史，
其後已建立實作 checkpoint（檢查點）；不表示驗收限制消失。
本輪前端驗證結果應以本次測試輸出及交付報告為準，不使用下方歷史測試數冒充新結果。

文件回覆已增加一般性條件行動契約，版本為 `document_grounded_v1.1_citations_v2_conditions`。
聚焦測試通過，但真實驗收未完成：EVAL-013 一次請求收到 HTTP 503；
EVAL-017 一次生成成功且引用有效，終端中文擷取損壞，完整品質審查不能宣告通過。
EVAL-002 沒有重跑，維持供應商可用性無法判定。
沒有新檢索／向量 API（應用介面）呼叫、資料庫寫入、寄信或結案。
既有兩案來源及工單快照不變；7 份啟用文件、12 個區塊、12 組有效向量不變。
因此本輪不切換展示主版本、不宣告正式凍結、不提交；保留工作樹修正與失敗證據。
`DOCUMENT_RAG_V2_FINAL_ACCEPTANCE.md` 的最新收尾段落優先於下方歷史快照。

## 執行中的正式路徑

### 目前新增能力與切換邊界（2026-10-04）

下方 Article-level RAG（文章型檢索）仍是預設 `RAG_MODE=legacy` 路徑。
`RAG_MODE=document` 是獨立、明確選擇的文件路徑，不混合文章來源、不無聲回退。
文件模式要求 PostgreSQL；SQLite 在啟動建表前被拒絕。

- Phase 5：隔離 DB 已保存 7 份文件、12 個 chunks（切塊），12 個真實 Gemini 文件向量全部成功；重跑全數跳過，7 份版本已通過完整性檢查啟用。
- Phase 6–9：精確餘弦檢索、追加檢索紀錄、草稿綁定檢索紀錄、引用驗證與分離客戶回覆已實作。
- Phase 10：文件來源版本／章節／頁碼與內部引用按鈕已接入既有工作台；人工最終回覆不含系統加入的引用標記。
- Phase 11：25 案真實查詢向量與 PostgreSQL 檢索已執行；16 案正向指標的文件 Hit@5=100%、必要章節 Recall@5=100%、MRR@5=0.96875。
- 生成驗收未完成：目前最新結果有 6 個成功草稿；EVAL-017／EVAL-002 供應商 503 未取得可用新草稿；曾有引用驗證失敗，沒有放寬驗證。配送草稿仍需核對承運商查詢前置條件。
- 最新受控驗收已結束：EVAL-017 新生成 1 次成功並通過本案有據性檢查；EVAL-002 新生成 1 次仍回 503／UNAVAILABLE，未接受；EVAL-013 未重生，既有稿因承運商查詢前提未保留而判有據性 FAIL。上述 6 個成功草稿與 503 描述是前次快照，不是本轮新結果。新受控紀錄另存 `backend/evaluation/document_rag_v2_controlled_acceptance_2026-10-04.json`，舊證據不覆寫。
- 沒有正式 cutover（來源切換），沒有 Frozen（凍結）宣稱。舊指標不能當作新文件檢索成果。

詳見 `DOCUMENT_RAG_V2_FINAL_ACCEPTANCE.md`、`OWNER_TECHNICAL_GUIDE.md`。
下方「尚無持久化／檢索／引用」描述是 Phase 5 前歷史快照，不再代表最新工作樹。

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

**尚無：正式 corpus／embedding persistence、document retrieval、RetrievalRun 寫入、Citation。**
Phase 5-1 已重新啟動 Docker，七次 engine check 跨 64 秒通過。
隔離容器僅綁定 `127.0.0.1:5433`，DB 為 `ticket_copilot_rag_phase5`。
PostgreSQL 17.11／pgvector 0.8.7、vector(3072) 真實提交讀回、模型讀回、跨 metadata FK 與約束已通過。
僅建立隔離 schema；沒有匯入正式語料、保留測試資料或呼叫 Gemini。
詳見 `DOCUMENT_RAG_PHASE5_1_ACCEPTANCE.md`。原 Windows PostgreSQL 不變。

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
- 沒有新增 queue、ANN index、Hybrid Search 或 Reranking；Docker 僅用於隔離 Document RAG 驗證資料庫。
- `ARCHITECTURE.md`、`TECH_EXPLAINER.md`、`DEMO_SCRIPT.md` 已標 Historical / Superseded；保留歷史，不作現況依據。
- Phase 1–4 文件是各階段成果記錄；`backend/DEMO_DATASET.md` 仍描述可用種子工具，無需封存。

## Phase 5 尚需先決條件

使用者已批准自主 Phase 5–11；隔離 PostgreSQL／pgvector 的 Phase 5-1 先決條件現已通過。
先前 Docker 引擎中止的原因未定；重新啟動後未重現，沒有據此推論 WSL／虛擬化／ACL 故障。
尚須整合版本啟用／冪等匯入／embedding input hash 與 resume；這些不屬本輪完成項目。

## 歷史驗證快照：Pre-Phase-5 Closeout（不是目前 Phase 5-1 結果）

- 後端完整隔離回歸：197 / 197；新增文件安全 6 項、共用向量驗證 4 項。
- 前端呈現／安全回歸：21 / 21；實際瀏覽器互動回歸：3 / 3。
  瀏覽器使用真實 App 與隔離模擬 API，不是 Gmail／PostgreSQL 整合驗證。
- 既有 PII 三個外部邊界乾跑通過；沒有 Gemini 外部請求。
- npm lint、npm build、pip check、git diff --check 通過。
- 30 個離線 chunks 通過新文件安全入口，輸出與來源逐字相同，來源檔案位元組未變。
- 不變更 P1-1～P1-5、前端、資料庫結構、提示詞、檢索排名或郵件工作流程。
- 未進入 Phase 5；尚無真 PostgreSQL／pgvector integration 驗收結果。
