# Runtime 審查與 Demo Freeze 報告

2026-10-10。最新範圍：客服主流程、登入／Session、純規則引用與用語工具；AI 品質評分 NO-GO。

## 結論：READY_FOR_LIVE_ACCEPTANCE

真實 Chrome／PostgreSQL 已完成 TK-0043、0044、0045：Web Form → 客服接收 → 人工回覆 → 模擬發送結案 → 刷新讀取。客戶不能讀內部工單、登出撤銷存取、重複發送拒絕、知識語料指紋未變。**此輪 AI／Embedding 呼叫 0，不等於完整即時 AI 流程已驗收。**

目前 8000／5173 運行服務未套用本輪所有後端／啟動修改；正式展示前須一次受控 stop/start。保留既有資料、研究與未提交工作；沒有部署、commit、push 或資料庫 Migration。

## A. Code Review 結果

| 類別 | 發現問題 | 本輪修正 | 剩餘限制 |
|---|---|---|---|
| Backend | UI 關閉但品質 API／worker 仍可載入，草稿可能自動 enqueue | 正式入口改為 draft_tools_api；移除自動 enqueue、worker 啟停、舊 quality_api 掛載 | 歷史研究服務／CLI 保留隔離；雲端預算安全保護未削弱 |
| Frontend | 舊品質頁／人工評分／前後比較殘留，普通 fetch 無期限 | 真正刪除 QualityPage、相關元件／路由／API 型別；普通請求 15 秒期限，保留原長模型請求期限 | 逾時不等於伺服器一定未保存 |
| Database | 顯示來源時讀入 3072 維向量；連線等待無明確期限 | sources_for_run 只讀必要欄位；pool_pre_ping、pool_timeout=5、connect_timeout=5 | pre-ping 有額外往返，非 SQL 加速保證；不新增索引或 Schema |
| RAG／關聯 | 壞資料可能使 draft 指向他單 RetrievalRun | 單筆／批次來源讀取均拒絕跨單關聯，新增反例測試 | 不修改歷史資料；現況唯讀 SQL 跨單數為 0 |
| Security | 免登入預設不符合本輪保留登入要求 | SupportDemo 預設受保護 Session 與獨立提交碼，保留 Origin／Cookie／權限檢查 | 舊運行中的免登入服務須重啟才切換；不是完整 RBAC |
| Demo Scripts | 每次 start 重走憑證／啟動；準備串行 | 同模式程序歸屬＋DB 健康＋安全設定驗證後沿用；前後端啟動並行 | 暖啟動秒數尚未驗收；舊狀態不接管、不盲目重啟 |
| UX／業務 | 模擬發送回應遺失被說成未提交 | 改為「無法確認是否保存」，保留文字，先核對狀態；Chrome 回歸通過 | 未送出編輯仍非永久保存，刷新可能遺失 |

審查聚焦正式入口、路由依賴、列表／詳細資料、保存、引用、人工編輯、模擬發送、Session 與啟動工具；沒有宣稱每份歷史實驗都已逐行審查。React best-practices skill 用於多元件修改後的載入、競態與狀態邊界檢查。

## B. 效能成果與限制

| 指標 | 改善前 | 改善後 | 結論 |
|---|---:|---:|---|
| Vite App chunk | 71.09 KB／gzip 22.57 KB | 65.36 KB／gzip 20.91 KB | 大小減少 5.73 KB，約 8.1%；gzip 約減少 7.4% |
| 基礎 index chunk | 223.64 KB | 223.68 KB | 未改善；不能宣稱整個 bundle 減少 8.1% |
| TK-0042 五筆來源查詢的向量文字 | 196,675 bytes | 0 bytes | 不再查詢向量欄位，來源原文／順序／標籤相同；不是 HTTP payload 減少量 |
| 同 run 配對 SQL execution | 0.086 ms | 0.066 ms | 單組小樣本有快取順序偏差，不推論普遍百分比收益；較早配對為 0.171／0.078 ms |
| 工單列表 API | 無可比基準 | 7 次：306.50、58.45、45.61、53.73、53.53、55.93、57.77 ms | 目前運行舊後端的唯讀現況；包含客戶端／建立連線，非純 DB 時間 |
| 暖啟動至 READY | 未量測 | 未量測 | 沿用與並行已實作，不能宣稱已量出加速 |
| 首頁可操作／登入／切換工單 | 無可比基準 | 尚未完成同條件量測 | 功能測試不等於效能達標 |
| 即時 RAG／模型生成 | 本輪未執行 | 本輪未執行 | 第三方生成延遲與本機處理不可混算 |

三項主要精簡：①避免向量 hydration（已量測資料量）；②移除評分 UI（已量測 chunk）；③取消品質背景工作與無意義重啟（尚無整體耗時收益數字）。12 筆 chunks 的 Seq Scan 不構成盲目增加索引的理由。SQL 計畫保存於 `work/runtime-freeze-query-plans.log`。

## C. 真正刪除 vs 隔離

- **刪除檔案**：`src/components/QualityPage.tsx`。
- **刪除正式元件／邏輯**：QualityPanel 的人工三項評分、前後比較、v3 面板與舊輪詢；qualityService 的主管／v3／人工評分 API 及型別；App／AppShell 的品質頁路由與選單。
- **解除正式接入**：main 的舊 quality_api 掛載／worker；document_reply_service 的生成後品質 enqueue。新增輕量 draft_tools_api，只提供純規則與模擬發送。
- **旗標**：啟動腳本不再設定 VITE_QUALITY_ENABLED／DRAFT_QUALITY_AI_ENABLED；正式 UI 不消費舊品質旗標。舊後端研究設定仍保留，不聲稱 repository 全數刪除。
- **保留研究**：quality_api、v3／v5／quality_review_v1、校稿模型、受控 CLI、Gold、結果與 manifest；正式本機入口不載入評分服務，研究測試明確 opt-in 掛載舊路由。
- **保留資料結構**：quality_models、既有表／Migration；新規則用獨立 `draft_rules_only_1`，不覆寫／誤讀舊 AI 結果。
- **Dependencies**：沒有新增、移除或升級套件；Azure／Gemini 還有正式生成或研究用途。
- 過時評分 UI 測試改為驗證入口不存在、無付費 POST、規則保存；沒有修改 Gold。

## D. 測試與證據

| 層級 | 結果 | 指令／限制 |
|---|---|---|
| 完整後端離線 | 579／579，52.498 秒 | backend 下 `.venv/Scripts/python.exe -B tests/run_offline.py`；Fake／SQLite、封鎖非 loopback，不是真實模型 |
| 完整前端 | 69／69，218.597 秒 | `node --test --test-concurrency=1 tests/frontend/*.test.mjs`；Chrome＋合成 API 及純工具測試 |
| TypeScript／production build | PASS | `npm.cmd run build` 含 tsc；Vite 1.07 秒不是首頁可操作時間 |
| ESLint／Diff | PASS | `npm.cmd run lint`、`git diff --check`；CRLF 警告非格式錯誤 |
| 啟停安全 | PASS | `scripts/test-demo-tooling.ps1`：語法、子程序歸屬、錯誤身分拒絕、不影響無關程序、重複 stop |
| 真實 DB＋Chrome | PASS | 使用者隱藏輸入密碼執行 `verify-dual-role-local.py --create-synthetic-records --prompt-db-password`；TK-0043～0045 各一收據／resolved，無模型／實寄 |
| Session／雙角色 | PASS | 登入刷新保持、HttpOnly、獨立客戶拒讀工單、登出撤銷、列表刷新保留 dirty text |
| 已存 AI 草稿唯讀 | PASS | TK-0041／42 有引用；DB model 為 gemini-3.5-flash-lite，12 筆向量均 3072 維；非本輪生成 |
| 新規則工具 | 離線 API／Chrome PASS | 去重、刷新、跨單拒絕、不呼叫 SDK；真實 PostgreSQL 規則 POST 本輪未單獨驗收 |
| 即時 AI／首次真人 | 尚未驗收 | 本輪外部 AI 呼叫 0，不沿用舊授權，不以自動 Chrome 冒充首次真人 |

初輪前端多個 Vite／Chrome 並行發生載入逾時，未算 PASS；逐檔全套後 69／69。初輪後端 main hash 記錄未同步失敗，新增明確授權 overlay 記錄本輪修改，歷史 baseline／Gold 不改，再全套 579／579。

證據：`artifacts/dual-role/postgresql-result-1791643094790359400.json`、`browser-result.json`、三張 case-completed 圖；`work/runtime-freeze-{backend,frontend,build,lint,postgresql,query-plans}.log`；`runtime-freeze-manifest.json`。

## E. 剩餘風險與最終放行

1. 重啟一次新版服務、客服預登入、核對設定；未實測暖啟動秒數。
2. 本輪沒有即時模型／Embedding 授權；最終版即時 AI／RAG 仍需獨立驗收。既有 TK-0038 等歷史成功不冒充本輪成功。
3. 真人首次操作及新規則工具在真實 PostgreSQL 的保存尚待最終驗收。沒有已知核心阻斷 bug，但未測不等於已證明 P0／P1 全部為 0。
4. **重新開啟工單目前沒有正式 API／UI**；本輪禁止新增功能，因此未新增，也未宣稱 reopen 已通過。若列為發表必要條件，這是尚未交付的範圍缺口。已結案唯讀／重複結案拒絕有測試。
5. 外部網路、額度及模型語義仍有不確定性，失敗可人工處理；來源合法不等於語義正確。評分不展示也不在背景執行。

沒有刪除工單、表、Docker volume；無 canonical／Prompt／RAG 核心／Embedding 變更。本輪停止修改、進入功能 Freeze；不得把未驗收項包裝為 DEMO_READY。
