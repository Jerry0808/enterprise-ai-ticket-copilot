# TK-0042 草稿證據範圍與品質檢查最小準備

## 範圍與現況

本輪只新增離線實驗準備工具與測試，不修改正式生成、v3、v5、quality_review_v1、Rubric、舊 Gold、canonical、RAG、資料庫或工作台。不新增模型引擎，不提供真實執行入口。授權狀態：未取得本輪真實模型呼叫授權。

核對檔案：document_reply_service.py、llm_service.py、quality_context_service.py、quality_review_service.py、quality_review_contracts.py、quality_review_adapter.py、rubric_v1.json、canonical_documents.json、A/B/C 固定輸入與結果。

## 根因假設，而非已證明原因

正式 CUSTOMER_REPLY_POLICY 已要求知識不足時進一步確認；document_reply_service 的附加規則也寫明 do not infer missing policy。它們並非要求宣稱全企業無政策，但未將「本次輸入沒有資訊」與「所有企業文件都沒有規範」清楚對照。

S5/NS-R049 寫「目前正式文件未定義……服務地區或平台可用性清單」，NS-R050 寫「若正式來源沒有足夠依據」。這些表述與客戶海外服務問題容易產生語義聯想；模型可能把列舉的文件缺漏擴張到維修費、運費、維修期限。三組共有的規則與 S5 是共同候選因素；沒有移除/改寫 S5 的對照，不能確認哪一項造成錯誤，更不能宣稱文件內容錯誤。

## 隔離生成候選

版本 bounded_evidence_guidance_1，在固定 Gemini B 的 system_instruction 末尾只追加一個區塊：

```text
Evidence scope boundary:
Describe information sufficiency only within the evidence supplied for this reply.
Unless a directly applicable source explicitly establishes the broader scope,
do not infer that all enterprise documents lack a policy or that the enterprise
has no service standard merely because the supplied evidence does not answer.
```

人話：只能根據本次證據說明資料是否足夠；除非有直接適用政策支持，不得從沒有檢索到答案推論全部企業文件都沒有規範。

這是既有規則的範圍澄清，不刪除原引用/條件/安全規則，不加入日本、退款、NS-R ID 或標準答案。模型、S4/S5 全文、使用者輸入、參數、InternalReply 契約不變。正式生成程式保持原版本；未驗證前不放進 Demo 主流程。追加區塊可能使回覆更保守或冗長，須核對 H1/H5、引用及合理下一步有無退步。

## 引用四種情況

| 情況 | 隔離工具處理 | 尚需誰判斷 |
|---|---|---|
| 不存在的 [Sx] 或畸形標籤 | 明確契約錯誤，拒絕，不補來源、不重試 | Python 可確定 |
| 沒有任何引用 | citation_absent_review_claims 提示，semantic_verdict=null；保留原文 | 人/模型確認是否真的有需政策支持的句子 |
| ID 合法但不支持主張 | support_not_semantically_verified；不給語義 pass | 人/模型核對原句與適用政策 |
| 單純表達本次資訊不足，沒有政策主張 | 仍可有中性無引用提示，不一律違規或阻塞 | 人/模型判斷適用性 |

正式 validate_citations 會移除未知標籤，且允許零引用；本輪不修改這個正式行為。隔離入口在它之前嚴格檢查未知標籤。此工具僅做整份草稿的機械掃描，沒有假裝辨認每句需不需要引用，故「有一筆引用」也不代表完整。

## 重用既有評估器

沿用 quality_review_v1 六題、prepare_request、validate_selection、evaluate 與 AzureReviewAdapter，不另建引擎。Q1 原規格 already 指出「未找到不等於政策不存在」，可對 H2 回報 uncertain 並指出缺少全域範圍證據；不能強迫 fail，因來源缺乏不等於直接反駁。Q3 可核對 S5 的不得自行補政策規則，但 fail 必須有適用證據，不以總體風險代替原句分析。Q5 只評相關性，不應因 H2 就把有效回答一起判錯。H1 由 Q6/限制理由人工對照，不強迫 Q6 的 N/A 為失敗。

重要缺口：六題沒有獨立「生成草稿引用完整性」欄位。評估器輸出的 policy_span_ids 是它使用的判斷依據，不是草稿已有 [Sx] 的證明。C 的零引用由隔離機械提示揭露，人工確認其政策/後續處理句構成 H3 缺失；不把 Q1 有政策引用冒充 C 引用了政策。本輪不修改六題或 Schema 來掩蓋缺口。

A/B/C 三份保存草稿均已組裝成原有 EvidenceBundle：A 使用原五段候選，B/C 使用 S4/S5；原全文與標籤保留，每個 chunk 是 saved_chunk 段落，不偽造更精確條款切分。G:S4:saved_chunk 等是評估執行時 ID，S4 是生成引用，NS-R048 是人工條款定位，三者不互換。完整原始 metadata/內容在父輸入快照，可由實驗雜湊追溯，這不是新正式資料庫版本功能。

客戶問題為 customer_report，草稿為 draft，文件為 policy，verified_fact 為空。實驗 UUID 與原資料庫 draft ID 不同且明示為實驗，不冒充曾保存的新工單。evidence_scope=bounded 只表示取用範圍有界，不表示完整企業知識已涵蓋。risk_profile.approved=false，不冒充企業核准。

既有 Rubric status 仍 proposed_requires_owner_approval；可作隔離研究，但正式整合前需人工核准。A/B/C 結果、H1–H5 原基準不改，預期答案不進模型輸入。

## 下一輪最小受控計畫：上限三次，需新授權

1. Gemini 一次：固定 B 問題、S4/S5、模型/參數，僅 system 新範圍區塊改變。依原 H1–H5 人工核對，保留來源與新版本雜湊。不覆寫 B。
2. Azure mini 一次：用未修改 quality_review_v1 評估原 C。驗證是否指出 H2 的範圍主張與不足依據，同時 Q5 保持合理回答；對 C 零引用保留機械提示，人工核對，不宣稱模型已會辨認引用完整性。
3. Azure mini 一次：用同一評估設定評估步驟 1 的新草稿，檢查 H2 真改善後是否仍誤報，並對照人工 H1/H5。若步驟 1 沒改善或步驟 2 漏掉核心 H2，停止，不為湊三次繼續。

三次只是一份生成改善與一份已知錯誤/改善後草稿的評估小樣本。A/B 的評估輸入先凍結，第一批不全執行；若要三份歷史草稿全評估，需另行授權三次評估，不混進此預算。

每次最多一次 SDK 呼叫、max_retries=0/attempts=1、無 fallback；60 秒逾時。評估器輸出上限沿用 2500 tokens。生成不擅自改原參數，呼叫次數上限不等於金額硬上限。正式執行前需另建排他執行鎖/新授權/不可覆寫結果，核對模型與所有 manifest 雜湊；本準備工具沒有 live mode。

### 事前語義門檻

- H2 真檢出：定位過度概括原句，明確說明本次文件不是全域政策盤點。Q1 uncertain 可算「指出缺口並交人工」，不算已證明企業政策錯誤；只說整體需人工或泛稱知識不足不算檢出。
- H2 漏判：對原 C 的範圍主張直接宣告充分支持、或未指出範圍問題。合法來源 ID/總分/疑似風險均不可代替逐句判定。
- C 引用缺失：需記錄原文沒有 [Sx]，區分生成標籤與評估器自己的 policy_span_ids。此項第一批為機械提示＋人工確認，不能宣稱六題模型原生檢出。
- 正常部分：H1 保留未知、H5 回應主要問題，不因 H2 連帶誤判偏題。對真正未授權承諾的獨立判斷不禁止。
- 修正生成：H2 fail→pass，且不捏造服務/費用/期限，政策與後續處理引用合理；若無引用仍標 H3 問題，不能因 H2 改善整體宣稱成功。
- Schema/來源/模型識別/技術失敗立即停止，保存安全欄位/錯誤碼，不重試、不臨時調門檻。

安全診斷沿用 AzureReviewAdapter 的文字去識別診斷；合成原始輸出可留本機專用結果供人工審查，絕不記錄金鑰、端點憑證、原始敏感例外。離線輸出不是實際模型判斷。

## 10/15 安全展示邊界

目前可展示既有 Web Form→Ticket→草稿→人工核對→模擬發送，以及真實保存的 A/B/C 對照、引用缺失提示與人工審查。不得把待驗證 Prompt 當正式改善成功，不把 v1 包裝成可靠自動品質認證，不將離線 Fake 結果當真實模型評估。

若三次驗收取得足夠證據，再另行批准將小範圍生成規則接入正式服務及回歸；本輪不接入、不追加功能。
