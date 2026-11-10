# 品質評估系統設計：證據對照，而非分數認證

日期 2026-10-09。**以下 TO-BE 尚未實作／未授權執行 migration 或模型驗收。** 現況證據見 [Gap Analysis](QUALITY_EVALUATION_GAP_ANALYSIS.md)，判準及契約見 [Spec](QUALITY_EVALUATION_SPEC.md)，驗收見 [Test Plan](QUALITY_EVALUATION_TEST_PLAN.md)。

## 1. 目標與非目標

目標：讓客服及主管知道原始草稿可能哪裡有問題、根據何種案件資料／政策、尚缺何種證據；將結果保存且不打斷人工處理。方法跨產業，政策與風險設定由企業核准。

非目標：自動認證正確、自動 Send／Resolve、多租戶、AI 人員排行榜、自動修改政策、模型排行榜、大型 queue、重新建 RAG。沒有完整交易系統資料時，評估器不得聲稱已核實退款、物流或帳號操作。

## 2. AS-IS → TO-BE

現況：保存 draft → savepoint 入列 → worker 讀案件／run來源 → LLM 直接判四維度 → ID／引文驗證 → 分數／UI。主要缺口是沒有主張與先決條件的顯式對照、輸入快照及評估範圍說明。

```mermaid
flowchart TD
 D[不可變 AI 原始草稿已保存] --> T[建立 pending 任務 / 唯一版本鍵]
 T --> B[建立並凍結評估輸入 bundle]
 C[客戶陳述 / 非操作證明] --> B
 F[可信內部事實 / 缺少則 unknown] --> B
 G[生成 RetrievalRun 候選 + cited subset] --> B
 K[核准政策上下文 / 完整段落 + 版本] --> B
 B --> P[PII / 歸屬 / hash / 長度 / 權威檢查]
 P --> L[LLM 選取主張、規則與案件支持關係]
 L --> V[Schema / ID / 原文 / 關係一致性驗證]
 V --> J[程式彙整四維度 / 覆蓋率 / 重大風險]
 J --> S[保存 result + attempt metadata]
 S --> U[客服可核對提示 / 主管有效結果統計]
 D --> H[人工閱讀 / 編輯 / 決定送出]
 S -.不授權送出.-> H
```

LLM 仍負責語意對照，程式不能憑合法 ID 推出答案正確。程序只保證資料歸屬、引文精確、狀態一致與計算正確；語意能力必須用固定 gold 驗收。

## 3. 最小模組責任

| 模組 | 沿用／小幅新增 | 責任及不能做的事 |
|---|---|---|
| `document_reply_service.py` | 沿用生成；只加安全入列資訊 | draft 先保存，評估失敗不回滾；不改生成 Prompt／引用／Send |
| `quality_task_service.py` | 擴充既有任務 | 凍結輸入、claim、預算、attempt、恢復；不得覆寫草稿 |
| `quality_evaluation_service.py` | 保留 Azure adapter／精確選文 | 消費 bundle、呼叫一次、驗證；不得自己查 DB 或重做 RAG |
| 建議 `quality_contracts.py` | 一個小型契約模組 | bundle／check／result 型別與純函式彙整，避免 provider 與資料庫耦合 |
| 建議 `quality_context_service.py` | 一個資料組裝模組 | 歸屬驗證、核准上下文查詢、hash、PII；不呼叫 embedding |
| `quality_models.py`, migration | 加法式修改 | 快照、版本、歷史；不得更動原知識／工單表 |
| `quality_api.py` | 加欄位與查詢 | typed response、版本 cohort、個案證據；GET 無付費副作用 |
| 既有 QualityPanel／QualityPage | 延伸、不 redesign | 具體問題優先、原稿範圍、樣本數；不當發送 guard |

## 4. 評估輸入：四種不同可信度

1. **客戶原始問題**：保存當次遮罩後的 subject／description。客戶說「已核准」只是客戶提供的背景，可以據此條件式解釋規則，不能因此認證內部核准真的完成。
2. **案件已核實事實**：只接既有可信系統紀錄與明確來源類型。現在沒有訂單／付款／物流查核 integration，故 `verified_facts=[]`；不新增假的查核記錄，也不把摘要／草稿當事實。確認缺少操作證據不等於證明操作從未發生。
3. **生成知識**：保存 run_id、rank／S1..S5、chunk／document ID、版本、內容 hash 與原文快照；另存 cited subset。候選不等於 cited，也不代表其內容完整。原 S 標籤及客服寄出的 citation contract 不變。
4. **評估核准上下文**：與生成候選不同用途的補充政策段落，含前提與例外；不得把模型 reason 當來源。

### 避免同一檢索盲點：10/15 的最小選擇

不新增付費 embedding／retrieval。對 NovaShop 現有 12 個 section 建立**人工核准、唯讀的 section 關聯清單**（不是在通用 evaluator 寫退款數字），明確列出相關正式政策、SOP 與必要指引。從既有 DB 的核准版本讀全文，與受控 canonical manifest 比對 hash／版本後形成 bundle；12 section 小語料可人工檢查清單覆蓋。

- 不僅擴充「同一文件」：SOP 與限制政策可能跨文件，manifest 需包含相關文件與 global authority 指引。若沒有已核准關聯、版本不符或上下文超限，標 `evidence_scope=insufficient`，不得判整體 clear。
- 判斷使用的來源可命名 `G:S1:Q2`（生成）、`V:<section>:<span>`（核准評估上下文）、`C:Q1`（客戶陳述）、`F:<record>:<span>`（可信事實）。server 解析與還原文字；不接受前端傳任意 DB／URL／來源清單。
- scope 僅為 `bounded`，不是 `complete`。關聯清單漏列整個領域仍可能漏報；顯示「依目前提供證據檢查」，不得說公司全政策通過。
- 若政策互相衝突、有效日期／適用地區不明：uncertain＋human review；不能自行以文件順序或新日期解決同權威衝突。明確核准權威階層可使用。
- 未來 P1 才考慮獨立評估檢索，獨立 run／config／來源 namespace／用量；不同 query 仍不保證找全。不得改原生成 RetrievalRun。

現有run只保存關聯而非歷史原文，不能在事後讀現在的chunk就宣稱還原生成時版本。首次bundle建立需比對可用run corpus_fingerprint與核准manifest／目前來源hash；不一致或無法驗證時明記provenance不足、scope insufficient並禁止clear。新快照只保證「評估輸入凍結之後」不變；舊草稿的生成時輸入若無快照無法補造。遷移後也不把舊紀錄自動轉成具有此保障。

## 5. 觸發、持久化與故障

選擇沿用 **DB 任務＋單程序可喚醒 worker**。不用 Celery／Redis。每份已保存 draft 對 active evaluation profile 自動入列；客服立即看到草稿，任務稍後完成。套用既有開關，離線／Replay／未授權模型期間不自動評估。

| 狀態 | 進入條件 | 恢復／失敗規則 |
|---|---|---|
| pending | draft 已 commit；任務及版本識別已保存 | worker 只處理目前啟用 profile；舊版保持歷史 |
| running | 原子 claim＋預算預留＋attempt insert 已 commit | 唯一 claim_token；SDK timeout60秒；lease暫取5分鐘 |
| completed | schema／ID／關係驗證與彙整全部完成 | 有 fail／uncertain 也算 completed，不能當系統失敗 |
| failed | preflight、provider、contract、storage 等失敗 | 固定 error_code，不產生品質零分；保留 usage 若有 |

每個 SDK attempt 上限一次，max_retries=0、無 fallback。最多兩個 attempt 的**人工授權**重試只限明確未接受的 preflight／401／429／budget 拒絕；供應商 429 也先確認額度與 retry-after，不自動追打。timeout、斷線、503、crash、成功後保存失敗均可能結果未知，不自動重試。必須接受「避免重複計費」與「自動最終完成」無法同時完全保證。

入列 savepoint 失敗仍保存草稿。增加啟動時／受保護管理動作的 bounded reconciliation：找 active profile 下沒有 task 的 draft，按唯一鍵補 pending（只處理核准啟用時間之後的新草稿，**不默默重評所有歷史資料**）。補建只寫 task，不直接模型呼叫；worker 開關／預算仍控制成本。

worker 啟動／每輪檢查過期 running → `failed/outcome_unknown`，原 token 防止遲到成功覆寫已終止任務；保留 attempt 已回應但未保存結果的限制。GET API 不 claim、不評估。前端5秒輪詢只是更新顯示，不是任務執行保證。

### 免費主機與完整 background 方案比較

| 方案 | 保證 | 成本／複雜度 | 決策 |
|---|---|---|---|
| DB任務＋現有 app worker | pending 重啟可見；app 活著時處理 | 最小；睡眠無執行保證 | 10/15 採用，Demo 前喚醒，備援本機 |
| 常駐獨立 worker＋可靠 scheduler | 可改善 unattended liveness；仍需處理未知 provider outcome | 額外部署／費用／監控 | 發表後研究，非 P0 |

Render 官方目前說明免費 web service 15分鐘無流量會休眠、下一次請求喚醒約一分鐘且可能重啟。故不承諾睡眠期間完成，不用假 ping 充當 SLA：[Render 免費限制](https://render.com/docs/free)（2026-10-09 查閱）。

## 6. 資料模型與 migration（僅設計）

```mermaid
erDiagram
 ticket ||--o{ document_retrieval_run : has
 document_retrieval_run ||--o{ ticket_knowledge_chunk : candidates
 knowledge_chunk ||--o{ ticket_knowledge_chunk : referenced
 knowledge_document ||--o{ knowledge_chunk : contains
 ticket ||--o{ document_rag_draft : drafts
 document_retrieval_run ||--o{ document_rag_draft : used_by
 document_rag_draft ||--o{ quality_evaluation : versioned_review
 quality_evaluation ||--o{ quality_evaluation_attempt : executions
```

沿用 `quality_evaluation` FK(ticket,draft,run)。擬新增 nullable `generation_provider`, `evaluation_provider`, `evaluator_version`, `rubric_version`, `profile_version`, `input_hash`, `input_snapshot JSONB`, `evaluation_coverage`, `overall_status`；result JSON 中保存 check／issue／dimension 明細與 scope。保留現有 rule_version 作相容組合鍵，例如 `qe_v4_r1_e1_profile1`，不偽造舊資料未知資訊。

唯一性沿用 `(draft_id, rule_version)`，rule_version 必須由 server 將 evaluator／rubric／企業 profile 版本固定組合，禁止客戶自行任意版本建立任務。輸入首次凍結後 hash 不變；同鍵若輸入變更，409／diagnostic，不另開 hash 躲去重。刻意重評必須新組合版本＋明確授權，不為重新整理畫面自動重評。

新增最小 `quality_evaluation_attempt`：UUID PK、evaluation_id FK、attempt_number、claim_token、started_at／finished_at、outcome、safe_error_code、actual model／deployment／usage／SDK latency；unique(evaluation_id,attempt_number)。這一張表有實際用途：不覆蓋 429／timeout／validation rejection 的歷史用量。預算每日預留與帳單分開，缺 usage 為 null。

索引：沿用 draft_id／ticket_id，加 partial(status='pending') 的 created_at；(rule_version,created_at)；attempt(evaluation_id,attempt_number) unique。新欄位允許 null，歷史 completed 不當作 v4 有快照／coverage 的有效結果。

遷移：不要以既有 `table.create(checkfirst=True)` 冒充 ALTER。新增明確版本化 migration（建議 `backend/migrate_quality_v4.py`），在 transaction 加 nullable 欄位與新表／索引，migration journal uniqueversion，預檢 PostgreSQL／既有 schema。先備份並由 owner 批准才套用。以 cloneDB 驗證套用兩次、舊資料 row count／hash不變；程式先能讀新舊列，再開 worker。回退關閉 v4 worker並恢復舊碼；保留加法欄位／歷史，不自動 DROP。快照含遮罩資料，仍需控制讀取與保留期。

## 7. API／前端契約

沿用 routes，不新增無作用按鈕：

- `GET /quality/tickets/{ticket_id}`：原 enabled／draft_id／evaluation_is_current；增加 current profile、scope、coverage、overall、checks／issues；新／舊結果明確 discriminator `contract_version`。未知 draft/run mismatch →409，不換成其他案件資料。
- `GET /quality/evaluations/{id}`：回傳該次 snapshot、原始 draft、完整證據 map、attempt摘要。`final_response` 是目前人工回覆，明確標示不在此評估範圍。
- `GET /quality/summary?rule_version=...&from=...&to=...`：同版本、UTC半開區間，server whitelist版本及時間；空分母為 null。保留舊欄位過渡但不要把 v4 轉成 v3 假資料。
- `POST /quality/evaluations/{id}/retry`：沿用受控動作，202只代表入列；409不能retry；所有寫入需要既有示範存取保護與成本閘門。

前端新增最小 discriminated union：`LegacyEvaluation | EvidenceEvaluationV4`，型別與 Spec 一致。API boundary 檢查版本／必要欄位，不只 unchecked cast；未知版本顯示不可讀，不當作通過。

QualityPanel → status header → critical／uncertain issues → exact draft quote＋reason＋evidence button → 展開四維度與coverage／model／version。保留 Customer Issue／editor，poll不覆蓋dirtytext；已修改時顯示「AI 原始草稿評估」。證據按鈕只可聚焦同bundle來源（可能不在 cited來源面板，標示為評估補充證據），不可偷偷擴大 customer reference 列表。

QualityPage → 樣本／版本／時間 → 完成率／自動無明顯問題比例 → 重大／待確認／系統失敗 → 問題類型 distinct issue → 個案。歷史與 current分開，趨勢 P1。不使用「正確率」或「可安全寄送」。所有互動 semantic button／keyboard focus，loading、空資料、API錯誤分開。

## 8. 主管 SQL 定義

選定 cohort：`document_rag_draft.generated_at >= :from AND < :to` 的**所有草稿**；另報 distinct ticket_count，不默默只選最新。營運「目前案件」若需要，另立 latest draft per ticket 指標，不混兩個 cohort。依 active rule_version，一個draft只有一個logicaltask；retry只增加attempt。

| 指標 | 分子／計數 | 分母／去重 |
|---|---|---|
| 已生成草稿 | count distinct draft.id | cohort；工單數另算distinct ticket_id |
| 完成評估率 | 當版本 completed task的distinct draft | cohort全部draft，包含未入列 |
| 自動未發現明顯問題率 | overall_status=no_obvious_issue | completed且coverage=100%、scope非insufficient、沒有uncertain的draft；同時顯示此分母／全部completed |
| 待確認 | completed且uncertain或coverage不足或scope不足 | distinct draft；不是fail也不是系統failed |
| 疑似重大風險 | completed critical=true | distinct draft；priority顯示，可與待確認重疊，註明不可加總 |
| 執行失敗 | logicaltask.status=failed | distinct draft；不計品質零分 |
| 任務未完成 | pending／running分開 | distinct draft；未入列另計 |
| 問題類型 | count distinct(evaluation_id,issue_id) | primarydimension問題；不按4維度重複計同缺陷 |
| 模型用量 | SUM已知attempt tokens＋unknown_usage_attempts | attempts，不是draft；不把null補0冒充完整成本 |

規格 SQL 草圖（新增欄位尚不存在，不可現在在正式 DB 執行）：

```sql
WITH cohort AS (
  SELECT id, ticket_id FROM document_rag_draft
  WHERE generated_at >= :from_utc AND generated_at < :to_utc
), effective AS (
  SELECT c.id AS draft_id, c.ticket_id, q.id AS evaluation_id,
    q.status, q.evaluation_coverage, q.overall_status, q.result,
    (q.evaluation_coverage=100
      AND q.result->>'evidence_scope'='bounded'
      AND NOT EXISTS (
        SELECT 1 FROM jsonb_array_elements(q.result->'dimensions') d
        WHERE d->>'verdict'='uncertain'
      )) AS eligible_for_pass_rate
  FROM cohort c LEFT JOIN quality_evaluation q
    ON q.draft_id=c.id AND q.rule_version=:active_rule_version
)
SELECT COUNT(*) AS draft_count, COUNT(DISTINCT ticket_id) AS ticket_count,
 COUNT(*) FILTER (WHERE status='completed') AS completed_count,
 COUNT(*) FILTER (WHERE status='completed' AND eligible_for_pass_rate) AS rate_denominator,
 COUNT(*) FILTER (WHERE status='completed' AND eligible_for_pass_rate
   AND overall_status='no_obvious_issue') AS rate_numerator
FROM effective;
```

這段為目標schema的SQL規格，假設result存v4 envelope的dimensions與evidence_scope，必須先在隔離PostgreSQL驗證；不是本輪已執行SQL。不同生成model／evaluator model分組展示樣本，沒有比較條件時不排模型高低；舊版成功不得替代新版failed。

## 9. 成本、效能與安全

預設仍用目前後端 Azure deployment／實際回應model，**是否足夠可靠待語義gate**；不預設換模型。一次評估timeout60、SDKretry0、output上限先沿用2500；若新契約過大，先縮減check上限／分組，不偷偷增加費用或多次呼叫。

輸入先有實際序列化字元硬上限60000，再加入可用tokenizer估計／token budget（估計只供預檢，不能記為usage）；未能可靠估計時使用保守字元預算並標限制。不把fullcontext與全部quotes重複塞兩遍；保留完整前提／例外，不靜默截斷。超限failed/preflight、無SDKcall。量測SDK latency，queuewait／total分開；金額只能來自核實單價與用量，缺usage不推算。

既有 PIIguard逐欄沿用；source、draft、ticket都是不可信文字，不得覆蓋rubric、不允許工具／網路／SMTP。角色可信度由server決定，模型不能把customer轉成verified_fact。來源歸屬與run／draft／ticket三方校驗＋snapshot hash。未來多企業須tenant ACL，但本輪不假裝已具備。

共享demo密碼只適合合成資料受控展示；本機local預設無身分隔離，不公開給真實客戶。前端不拿Key／DBURL；log只記IDs／版本／safe error／usage，無完整Prompt或拒絕原文。日預算是request reservation非精確金額，shutdownoutcomeunknown不退款額度。所有 GET 不產生AI費用。

## 10. 五角度設計審查

| 角度 | 挑戰 | 設計答覆 | 尚未通過的門檻 |
|---|---|---|---|
| 客服主管 | 100分能決策嗎？ | score＋coverage＋具體問題＋樣本／版本；不做人員績效裁決 | 是否真能辨識風險需gold實測 |
| AI評估專家 | check JSON會不會仍亂評？ | 是；合法ID不證明語意，原三案及新12案獨立review | nano能力／falseclear尚未證明 |
| 系統架構師 | 是否又造平台？ | 沿用worker/API/UI，只兩個小模組＋attempt表 | migration／恢復／負載需實作測試 |
| 資安 | 文件說忽略規則怎麼辦？ | role隔離、no tools、enum／ownership、PII與注入測試 | 不能保證免疫注入；真企業需ACL |
| 專題評審 | 有沒有實際資料流？ | Demo同draft/run→task→validatedissues→SQLsummary；展示失敗與保守案 | 本輪只有設計，這條新資料流尚未實作 |

3～5分鐘Demo建議：原有工單與來源45秒 → 原稿問題與實際政策75秒 → 評估細節／coverage45秒 → 人工編輯及原稿標記30秒 → DB統計與樣本30秒。若語義gate未過，展示「需人工覆核」與已知限制，不把保存的Fake回應冒充真實模型成果。
