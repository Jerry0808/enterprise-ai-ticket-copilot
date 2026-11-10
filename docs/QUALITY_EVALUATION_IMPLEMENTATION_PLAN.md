# 品質評估實作計畫：先驗語義核心，再接管理數據

> 後續進度：owner已批准最重要的下一階段。本輪完成的是下述「離線核心縱切」，不是全部P0或付費模型驗收。實作與測試報告見 [OFFLINE_EVIDENCE_SLICE_20261009.md](quality-acceptance/OFFLINE_EVIDENCE_SLICE_20261009.md)。以下原始規劃及授權限制保留作歷史；資料庫與正式服務整合仍未執行。

日期2026-10-09；發表2026-10-15。**本文件不是實作批准。這輪只設計；禁止付費呼叫、migration、產品修改、commit／push。** 以下工時是熟悉現有架構後的工程估計，不是保證；外部授權／provider失敗時間不含在內。

## 1. 第一個且最重要的下一階段

**Evidence bundle＋主張／政策前提對照的離線縱切原型**，不要先做新圖表或把Prompt再加長。

完成定義：原三案gold未改；將正確退款、條件跳躍、無來源保守答覆組成有角色的不可變bundle；Fake SDK產生checks後可還原原文、拒絕非法ID／草稿自證、彙整四維度與coverage。能逐條展示「NS-R023要求什麼、案件有哪些／缺什麼、草稿承諾什麼」。只有這個離線gate通過，才安排另行批准的3案真實probe；未過不得把新分數接到主管頁宣稱可靠。

## 2. 實際檔案修改清單（全為待實作）

| 檔案／函式 | 修改目的 | 影響／禁止擴大 |
|---|---|---|
| 新 `backend/services/quality_contracts.py` | bundle/check/issue/result型別、純彙整函式 | 不建立genericframework；不改草稿InternalReply |
| 新 `backend/services/quality_context_service.py` | ticket/run/draft歸屬、遮罩快照、span map、核准section清單、hash | 不新embedding／RAG；不把所有企業政策寫程式 |
| `backend/services/quality_evaluation_service.py`: evaluate/schema/validate/summarize | provider選取checks契約、角色及ID驗證、v4結果 | 沿用Azure timeout/retry0/usage；生成Prompt不動；v3歷史保留 |
| 新 `backend/tests/test_quality_evidence.py`；既有test_quality_evaluation | 純schema、角色、前提、計算、gold fixture | Fake與語義驗收分開 |
| `docs/quality-acceptance/v4-cases.json`（新） | 14案bundle與人工核准gold、riskprofile | 不改v2-cases／舊audit／原25cases |
| 核准測試manifest（建議同acceptance目錄） | section關聯與riskprofile的合成Demo設定 | serverreadonly；標示待owner核准；不改canonical |
| `backend/quality_models.py` | 加snapshot／versions／summary、attempt表 | nullable相容，保留舊quality列；不改Ticket／知識表 |
| 新 `backend/migrate_quality_v4.py` | 顯式加法migration／版本journal | 先clone驗證，owner備份批准；不可自動啟動DDL |
| `backend/services/quality_task_service.py` | freezeinput、attempt、reconcile、去重／claim／恢復 | 不引入queue；unknown不自動retry |
| `backend/services/document_reply_service.py`: 入列邊界 | 傳必要快照識別，保留savepoint與先保存 | 不改生成規則／引用validation／SendResolve |
| `backend/quality_api.py` | typed v4/legacy、snapshot明細、cohortSQL | 保留routes；GET不付費；不開未授權讀取 |
| `src/services/qualityService.ts` | v4 union及邊界驗證 | 無新全域state／framework |
| `src/components/QualityPanel.tsx` | coverage、primaryissue、來源聚焦、原稿範圍 | 不改editor／dirty guard或整頁layout |
| `src/components/QualityPage.tsx` | 明確樣本／版本、去重issues與cohort | 先不加趨勢／模型排行 |
| 既有 `test_quality_api.py`、`run_postgres_quality.py`、quality-interaction | API／真PG競爭／keyboard／錯誤／原稿回歸 | 隔離測試；不碰正式evaluationcases |
| `docs/DELIVERY_1015_ACCEPTANCE.md`, DEMO文件 | 按驗證級別記錄結果／限制 | 不把Fake稱真實AI或雲端PASS |

若cloneDB無法取得／欄位新增未批准，先只完成純函式原型與Mock，不偷偷向正式DB套用migration。

## 3. 可轉Issue的實作順序與DoD

| 階段 | 估時 | DoD／驗收 | 主要風險 |
|---|---:|---|---|
| 0 gold與企業profile確認 | 2–3h | 14案問題／draft／完整section／primaryissue／重大risk人工凍結；原三案不改 | 找不到獨立reviewer；保留owner-reviewed標示 |
| 1 離線核心縱切 | 6–9h | bundlehash、spanmap、角色、checks／issues／四維度／coverage全部測過；3核心案可說明 | 新契約太大；先界定24checks，超限不漏截 |
| 2 語義probe gate | 2–4h＋授權等待 | owner另批准最多3次；每案一次；critical前提必須抓到、正確及保守案不誤判 | nano仍無法遵循；停止接正式認證，不盲目付費修Prompt |
| 3 加法持久化與任務 | 6–9h | clone migration重複執行、舊資料不變；PG claim競爭、attempt歷史、pending恢復、unknown不retry、漏入列reconcile | DB權限／備份／跨metadataFK；不能拿SQLite代驗 |
| 4 API與統計 | 3–5h | cohort／版本／分母／issue去重真DBfixture正確；無資料null；current/historical隔離 | 統計混世代／多模型無樣本仍排名 |
| 5 工作台與主管呈現 | 3–5h | 原稿scope、coverage與問題優先；keyboardsource、輪詢不覆蓋dirty、空錯狀態 | 品質證據誤混成customer citations |
| 6 回歸與受控驗收 | 5–7h | 離線全回歸／lint/build；真PGFake；授權後固定模型集／人工review；本機備援 | 套件／雲端未完成；明確未驗證清單 |
| 7 Demo rehearsal／freeze | 2h | 3–5分鐘可展示同draft/run/task/SQL；前一天停止新功能 | 供應商429／睡眠；fallback保存案例與人工流程 |

總估約29–44小時，不含等待與重大模型語義重設計。若只剩20小時：階段0/1/2＋最小原稿狀態呈現，**不承諾全部新架構上線**；先保留現有工作台與已知限制。即使有40小時，模型gate未過也不能用UI包裝通過。

## 4. 10/15範圍

### P0

- 保留已存在四維度、來源精確驗證、task／UI／API，補可核對checks與邊界。
- 自動評估原稿、資料快照／版本、attempt用量、故障不影響原稿。
- Score＋coverage＋critical獨立旗標；主管真DB數據、明確樣本分母。
- 固定gold、模型小規模gate、人工review；真實結果與Mock明確分開。
- 原工單／RAG／引用／人工Send流程完整回歸；本機備援。雲端需另授權／實測，不因本設計宣稱已部署。

### P1 延後

多模型完整比較、獨立評估檢索、成熟可信交易factintegration、進階時間趨勢、完整第二產業、複雜權重／可編rubric UI、完整角色ACL、常駐worker。需要每項獨立驗收，不打包假設完成。

### P2 不做

自動發信／自動改政策、AI與客服排行、多租戶SaaS、大型queue／微服務、通用模型評測平台、自動模型選型。評分永遠不當發送授權。

## 5. 備援與停止條件

- 語義gate未通過：不標成可靠評估；品質提示保持「試驗性、需人工覆核」，展示具體失敗與人工核對，不換gold追過關。
- provider限流／timeout：保存failed／unknown，不重試；客服繼續原稿／手動回覆，使用既有persisted案例說明流程。
- migration／快照衝突：停v4worker，舊歷史可讀；不DROP／覆寫資料，clone修復後再批准。
- 免費雲端無executor：明示延遲，本機備援；不承諾always-on、不偷偷付費升級。
- 需要改生成Citation／RAG／embedding／Send責任界線才能解決：停止擴大，回報具體依賴。

## 6. 最終驗收報告必須分開

1. 新功能實作狀態與未完成項目。
2. 純函式／Fake測試；實PostgreSQL/Fake整合；前端攔截API測試。
3. 真實模型：case數、每案結果、確切model／usage、gold漏報／誤報、呼叫上限與實際數。
4. 人工獨立review是否完成；若沒有不能冒稱。
5. 雲端真E2E與睡眠／重啟是否驗證；未驗證就明寫。
6. 無Send／Resolve副作用、未改canonical與原25cases、舊資料保存、無秘密洩漏。

下一步只推薦階段0＋1的同一個「離線證據核心縱切」；等待owner批准後才能修改程式。不能直接繼續第2階段付費測試，也不能commit／push。
