# Owner's Technical Guide（維護者技術指南）

目標是能說明資料流、責任、交易和失敗，不是背 SDK 語法。
目前狀態與驗收限制見 `DOCUMENT_RAG_V2_FINAL_ACCEPTANCE.md`；本指南不表示已完成正式切換。

## 整體 mental model（理解模型）

```text
文件正文 → PDF → extraction → chunks.json → 文件／切塊資料表
  → 文件安全入口 → 文件向量 → pgvector → 完整後啟用
客戶郵件／表單 → Ticket → 本機個資遮罩 → AI 分析
  → 遮罩查詢 → 查詢向量 → 啟用的文件切塊 → RetrievalRun
  → Evidence → 帶引用內部草稿 → 格式驗證 → Generation
  → 客戶版本 → 真人看原信／查來源／改字 → 明確寄送
  → SMTP 接受 → 保存寄件結果／最終回覆 → 結案
```

AI 不核准業務行動。Knowledge（知識）證據不是操作授權；Citation（引用）不是主張正確證明。寄信不在 AI workflow（人工智慧流程）裡。

## Phase 5 — Understanding Handoff（持久化理解交接）

A. 一句話：把凍結語料與可續作的文件向量保存到隔離資料庫，全部準備好才可被使用。

B. 資料流：`chunks.json → hash/來源驗證 → inactive 文件/切塊 → 遮罩副本 → Gemini → 向量驗證 → 保存 → 全數檢查 → active`。

C. 核心檔案：`document_corpus_service.py` 管匯入、續作、啟用；`document_ai_safety_service.py` 準備外送副本；`embedding_validation.py` 拒絕無效向量；`document_rag_models.py` 保存文件與來源；`document_rag_phase5.py` 限制工具到隔離 DB。

D. 模型存在原因：Document 是文件版本身分；Chunk 是可檢索、可追溯的正文單位。向量是衍生資料，不可取代正文。沒有版本身分會讓新政策覆蓋舊證據。

E. 正常：匯入 7/12，向量成功保存，檢查後啟用；再跑跳過 12。

F. 失敗：第 6 個向量失敗，前 5 個保留；重跑只處理缺失／無效的，不把不完整文件啟用。

G. 不變條件：沒有完整正文、來源與有效向量的版本不可 active；外送只能用遮罩副本；API 呼叫不持有 DB lock。

H. 練習：在 fake-provider 測試中讓第二個呼叫失敗，觀察 resume 的 attempted／skipped；不要改凍結語料或真實 DB。

I. 五問：為何兩張表？為何有 input hash？何時啟用？何時 commit？重跑為何不重算？

## Phase 6 — Understanding Handoff（檢索理解交接）

A. 一句話：把遮罩後工單轉為查詢向量，由 PostgreSQL 找出最接近的正式文件段落。

B. 資料流：`Ticket → PII → RETRIEVAL_QUERY → vector validation → PostgreSQL <=> → diversity → Top-5`。

C. 核心檔案：`document_retrieval_service.py` 管查詢與排名；`ticket_ai_workflow_service.py` 重用工單遮罩入口；`embedding_validation.py` 管向量品質。

D. 模型：RetrievedChunk 是單次候選資料，不是保存成功的證明；KnowledgeChunk 才是正文權威。

E. 正常：查詢得到 5 個来源，一份文件最多 2 個。

F. 失敗：Gemini／PG 不可用，檢索失敗；不找 legacy 或記憶體向量假裝成功。

G. 不變條件：正式文件模式只檢索 active 文件；沒有原始 PII 的 query embedding（查詢向量）入口。

H. 練習：用 fake query embedding 測試驗證外送不含合成電話，不呼叫真實 API。

I. 五問：向量在哪算？距離在哪算？為何 exact？多樣性解決什麼？政策優先是否代表強塞政策？

## Phase 7 — Understanding Handoff（檢索證據理解交接）

A. 一句話：每次檢索是新的不可變來源集合，不覆蓋上一次。

B. 資料流：`候選 → open Ticket 短鎖 → 新 RetrievalRun → 排名/標籤/Chunk FK → commit`。

C. 核心檔案：`document_retrieval_service.py::persist_retrieval` 保存集合；`document_rag_models.py` 約束 rank/label/FK；`test_document_retrieval.py` 證明追加與結案保護。

D. 模型：Run 是一次查詢的身分與設定；TicketKnowledgeChunk 是該次使用哪些切塊。只有 Ticket→Chunk 不足以区分兩次不同查詢。

E. 正常：第一次 R1、第二次 R2，各自來源仍可读。

F. 失敗：保存前 Ticket 已結案，拒絕並回滾整次 run。

G. 不變條件：label/rank 在 run 內唯一；來源保存必須原子；舊 run 不被更新。

H. 練習：在測試中讓第二次來源不同，確認第一份證據沒改變。

I. 五問：為何需要 run？fingerprint 代表什麼？何時鎖 Ticket？為何不跨 API 鎖？重新檢索為何不能覆寫？

## Phase 8 — Understanding Handoff（草稿來源理解交接）

A. 一句話：每份 AI 原稿綁定當時的 run，而不是 Ticket 最新的一次檢索。

B. 資料流：`Ticket + R1 evidence → 外部生成 → 短交易 → Draft FK=R1 → 顯示仍用 R1`。

C. 核心檔案：`document_reply_service.py` 寫生成紀錄；`document_workflow_service.py::document_context` 找草稿綁定來源；`test_document_reply.py` 驗證後來 R2 不換掉 R1。

D. 模型：DocumentRagDraft 存原始生成身分、模型與 prompt version。不是核准表，也不是完整法律稽核；它避免舊草稿顯示新來源。

E. 正常：R1 生 D1；再有 R2 時 D1 仍看 R1。

F. 失敗：生成期間人工已結案，外部結果捨棄，不覆写工單。

G. 不變條件：AI 只更新 suggestion，不動 final response／resolved；generation 必須擁有同 Ticket 的 run。

H. 練習：跟讀測試裡 resolve_during_generation，說明為何生成前檢查不夠。

I. 五問：為何不是只存 Ticket 草稿？何時看最新 run？何時看草稿 run？生成後再次檢查什麼？人工改字的引用能否仍聲稱逐句正確？

## Phase 9 — Understanding Handoff（引用理解交接）

A. 一句話：引用只允許實際來源標籤，內部核對稿與寄客戶的文字明確分開。

B. 資料流：`persisted sources → [S1..] + 安全規則 → internal_reply → label validation → customer_reply → 保存兩版`。

C. 核心檔案：`document_reply_service.py::validate_citations` 處理格式與兩種表示；`llm_service.py::CUSTOMER_REPLY_POLICY` 保留 v1.1 安全規則；`test_document_reply.py` 驗證未知標籤與個資入口。

D. 模型：DraftRepresentations 是生成服務的輸出契約；客戶版不是 SMTP 臨時改寫，方便比較與人工編輯。

E. 正常：`規則。[S1]` 可查來源，客戶版為 `規則。`。

F. 失敗：只有 S1 卻輸出 S8，拒絕保存；舊草稿、原工單與證據仍保留。

G. 不變條件：格式有效不等於事实正確；公司未來行動仍須符合來源及前置條件。

H. 練習：把 fake model 的 S1 改 S8，確認沒有新 generation 保存。

I. 五問：為何不是 factual verifier？誰移除標籤？何時保留未知？來源不足能否不引用？模型失敗為何不能直接寄舊草稿？

## Phase 10 — Understanding Handoff（介面理解交接）

A. 一句話：讓客服查得到草稿來源，而不改掉原本工作台與人工責任。

B. 資料流：`GET tickets.document_context → typed frontend → 來源卡/內部引用 → focus → 人工編輯客戶版本`。

C. 核心檔案：`ticketService.ts` 對應 API；`TicketContext.tsx` 顯示來源；`DraftEditor.tsx` 分開兩版；`hardening-interaction.test.mjs` 檢查真鍵盤與人工字稿保留。

D. 模型：前端只持有展示資料與工作階段編輯狀態；來源權威是後端，不能自己重算映射。

E. 正常：Enter/Space 啟用 S1，聚焦來源；人工回覆不變。

F. 失敗：來源讀不到明確顯示失敗，不造假數量；人工可照原信繼續工作。

G. 不變條件：沒有可執行 HTML；晚到 AI 不覆蓋已開始人工寫的文字；內部原稿不可冒充人工新稿的逐句引用。

H. 練習：鍵盤走一次「原信→編輯→S1→來源→回編輯」，不碰寄送按鈕。

I. 五問：來源資料從哪來？哪版會寄出？改字後引用代表誰？何時遺失編輯？為何沒有新增 Approve 狀態？

## Phase 11 — Understanding Handoff（評估理解交接；未完成）

A. 一句話：分開驗證檢索、格式、內容與失敗，不用一個分數冒充全部品質。

B. 資料流：`固定 cases → 真查詢/PG → persisted run → metrics → 真生成 → label check → 人工 rubric → 切換決策`。

C. 核心檔案：`document_rag_v2_cases.json` 是標註契約；`evaluate_document_rag.py` 執行隔離案例；`document_rag_v2_actual_results.json` 保存實際結果；驗收文件記錄結果邊界。

D. 模型：必要章節是評估相關性標註，不是模型產生的真相。結果記錄與 generation/run 可互相查證。

E. 正常：一案檢索成功、標籤有效、主張及條件逐項可接受，才算生成品質通過。

F. 失敗：503 沒草稿；不能算品質 PASS/FAIL，不換模型。引用格式失敗可算格式驗證失敗，但不能猜內容。

G. 不變條件：沒有真實執行不填數字；章節召回不偷換切塊召回；未完整驗收不切預設模式。

H. 練習：手算一案必要章節集合與倒數排名，對照 JSON；不要為了讓它通過修改標準答案。

I. 五問：100% 是什麼分母？哪些案排除？為何 retrieval hit 不代表 answer correct？503 怎麼計？切換需哪些證據？

## 十個檔案：從哪裡 debug（排錯）

1. `backend/main.py`：API 与模式選擇，首先看是否連錯模式。
2. `backend/document_rag_models.py`：資料表與約束。
3. `backend/services/document_corpus_service.py`：匯入、向量續作、啟用。
4. `backend/services/document_ai_safety_service.py`：外送安全副本。
5. `backend/services/document_retrieval_service.py`：SQL 距離、候選、證據保存。
6. `backend/services/document_reply_service.py`：生成、引用、客戶版與草稿保存。
7. `backend/services/document_workflow_service.py`：階段失敗與部分成果。
8. `src/services/ticketService.ts`：前後端資料契約。
9. `src/components/DraftEditor.tsx`：人工版與內部版邊界。
10. `backend/evaluation/evaluate_document_rag.py`：驗收執行與證據。

## 十個概念與存在理由

Ticket：原始業務案件；Document：政策版本身分；Chunk：來源最小檢索單位；Embedding：衍生可重算資料；Input hash：實際外送版本；Activation：不完整知識不得被用；RetrievalRun：某次查詢身分；Evidence：當次排序與來源；Generation：草稿及當時來源；Final response：人類可決定的真正客戶回覆。

## 五個重要 state / transaction boundaries（狀態／交易邊界）

1. 工單先保存再外部 AI；AI 失敗不丟原信。
2. Corpus 匯入一個交易；錯一個不能半套文件啟用。
3. 每個向量 API 呼叫在交易外，成功後短交易保存，可續作。
4. 檢索與生成各自短交易檢查 open；生成期间不鎖 DB。
5. 寄件跨外部 SMTP 與 DB，無法單一原子交易；acceptance 不等於 delivery，承認不確定性。

## 五個重要失敗情境

安全入口失敗：停止外送；向量中途失敗：保留完成部分；檢索失敗：不生成假有據答案；未知引用或生成 503：保留工單與來源、人工作業；SMTP acknowledgment 遺失：人工查寄件狀態，不盲目重寄。

## 十個老師／面試官問題

1. 為何 AI 是協助不是決策者？
2. 為何用文件版本而非直接更新文章？
3. 為何目前一章節一切塊合理？
4. pgvector 相較記憶體 cosine 解決什麼？
5. 如何確保原始個資不送 Gemini？有哪些盲點？
6. 重新檢索後怎麼避免舊草稿來源變了？
7. 標籤存在為何仍可能有據性錯誤？
8. 續作如何避免重算？
9. SMTP 接受後 DB 失敗怎麼辦？
10. 哪些測試是真的 PG/Gemini、哪些只是 fake？

親手改一次：fake provider 失敗點、未知 citation 測試、來源卡的低權重資訊呈現、計算一案 recall。不該背：SQLAlchemy 語法、Gemini SDK 參數拼法、CSS 數值、vector 型別適配器實作。應理解它們在哪個邊界執行及失敗代表什麼。
