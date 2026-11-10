# 10/15 雙角色本機 Demo 放行報告

> 2026-10-10 最新 Runtime 審查與 TK-0043～0045 真實驗收見 [封版報告](RUNTIME_REVIEW_FREEZE_REPORT.md)。SupportDemo 依最新要求預設保留登入；下方免登入及品質研究描述是歷史紀錄，不代表本輪正式設定。狀態 READY_FOR_LIVE_ACCEPTANCE。

2026-10-10 增量：預設 SupportDemo 改為本機免客服登入、免客戶提交碼，同一瀏覽器兩分頁即可。新版已在運行中系統完成 TK-0037 的內建瀏覽器／既有 PostgreSQL 人工路徑驗收，收據與最終回覆一致，重複發送 409。詳見 `artifacts/local-no-auth-live/TK-0037-acceptance.md`。下方 TK-0033～0035 與登入／登出紀錄屬原受保護模式歷史；不代表免登入模式具有角色權限隔離。真實 AI／首次真人驗收仍待執行，不提前標為 DEMO_READY。

更新：2026-10-09。定位：NovaShop 虛構電商、合成工單。本機是正式展示路徑，不以雲端部署為條件。

## 放行判斷

**READY_FOR_LIVE_ACCEPTANCE，尚非 DEMO_READY。** 雙角色人工處理路徑已完成真實 Chrome、FastAPI 與 PostgreSQL 驗收。真實模型端到端與首次操作真人完整驗收仍是放行條件，不能以 Mock 或歷史 AI 紀錄替代。

## 已驗證

- 客戶獨立瀏覽器工作階段提交真實表單，得到 TK-0033、TK-0034、TK-0035；收據顯示真實編號與主旨。
- 客服預登入後刷新仍有效；另一個客戶工作階段不能讀取工單。
- 手動「更新工單列表」找得到相同案件；來源取自後端 channel（Web Form）。刷新列表不重設選取工單或人工文字。
- 三案依序人工編輯、模擬發送、刷新後保留相同最終回覆，結案後唯讀。
- 重複模擬發送被拒絕（409）；每案 PostgreSQL 僅一筆 demo_submission。
- PostgreSQL 直接查詢確認三張工單 subject/channel/status/final_response；使用 AI 標記為 false。
- 三案沒有 RetrievalRun、AI 草稿或真正 Email 發送紀錄。這是**人工路徑驗收**，不是 AI 成功證據。
- 登出 API 200，登出後刷新仍需登入，API 拒絕讀取。
- 知識庫前後指紋一致；未執行 Migration、未刪除資料、外部 AI 呼叫 0 次。

詳見 [TEST_EVIDENCE.md](TEST_EVIDENCE.md) 及本機 `artifacts/dual-role/` 安全紀錄。

最終回歸：後端 **480/480**、前端 **65/65**、工具測試 **7＋3**；lint、build、diff check 均 PASS。遵循 React 檢查準則檢視請求鎖、狀態所有權與可存取操作，沒有重設 UI。

## 本輪主要修改檔案

| 檔案 | 修改目的 |
|---|---|
| backend/services/demo_session_service.py、backend/demo_session_api.py | 有限 Session、明確登入／撤銷／刷新 |
| backend/services/demo_access_service.py、backend/main.py | 保留存取保護與寫入 Origin 檢查，移除原生 Basic challenge；Session 路由與外層 CORS |
| backend/support_api.py | 收據回傳真正保存的 subject |
| src/components/DemoAccess.tsx、src/services/apiClient.ts、src/services/demoSessionContext.ts、src/components/AppShell.tsx | 預登入、刷新恢復、顯式登出；憑證僅登入時使用 |
| src/components/SupportPage.tsx | 成功收據主旨及再填一筆，不虛構 Ticket ID |
| src/App.tsx、src/components/TicketListPanel.tsx、src/styles.css | 明確手動更新、篩選提示、請求鎖與舊 GET 覆蓋防護；不清除人工編輯 |
| backend/tests/test_demo_sessions.py、backend/tests/test_support_api.py、tests/frontend/support-interaction.test.mjs | Session／CORS／持久化／收據／重填回歸 |
| scripts/local-acceptance-server.py、scripts/verify-dual-role-local.py、scripts/verify-dual-role-browser.mjs、scripts/verify-demo-session-offline.py | 真實本機驗收、固定安全診斷、只核對既有資料的恢復模式 |
| docs/local-demo/change_manifest.json | 保留舊 main 隔離基線，登記本輪獲准的路由／CORS變更 |

Git 工作樹另有大量先前未提交成果；上表不把其他既有改動冒稱為本輪修改，沒有清除或還原它們。

## P0／P1／P2

| 等級 | 問題／驗收缺口 | 狀態 |
|---|---|---|
| P1 | 原登出後刷新驗收失敗 | 已最小修正；真實 Chrome／PostgreSQL session 重驗通過 |
| P1 | 未登入 401 被誤顯示為網路錯誤 | 已調整 CORS 外層順序；保留拒絕權限，補充離線回歸 |
| P0 放行條件 | 目前版本新工單真實 Query Embedding → RAG → 模型草稿 → 人工修改 → 模擬發送 | 2026-10-10 TK-0038 單案真實驗收 PASS；見下方補充 |
| P0 放行條件 | 至少一位首次使用者獨立完成全流程 | 尚未執行，不可用自動化替代 |
| P1 驗收風險 | 模型可能誤將客戶陳述視為已查核資料、引用合法但不支持主張 | 保留人工核對；三情境真實語義尚未驗證，不宣稱已解決 |
| P2 | 雲端、評估器整合、主管進階圖表 | 本次不做 |

已完成測試未發現其他阻斷性缺陷；不代表未測模型情境不存在問題。單案付費驗收已完成，但其他語義情境與真人驗收未完成前，不能標記 DEMO_READY。

## 2026-10-10 TK-0038 真實 AI 驗收補充

本機免登入 SupportDemo：Web Form → 真實 PostgreSQL → 一次 AI/RAG → 2 筆實際引用（5 段候選）→ 人工修改 → 模擬發送結案 → 刷新保留，單案 PASS。外部請求為 Embedding 1 次、草稿生成 1 次，品質評估 0 次；無實寄。使用 Codex in-app browser，不冒稱 Chrome 雙獨立工作階段或真人驗收。詳見 [TK-0038 evidence](../../artifacts/local-no-auth-live/TK-0038-acceptance.md)。狀態仍為 READY_FOR_LIVE_ACCEPTANCE。

## 實作與安全邊界

- HttpOnly／SameSite=Strict、8 小時、不含帳密的後端 Session；登出撤銷，後端重啟需重登，不是假稱可靠分散式身分管理。
- 客服密碼僅登入時送至後端；前端不存入 localStorage/sessionStorage。提交碼只在表單當次記憶體、遮罩顯示；刷新清除。
- Cookie 寫入要求允許的 Origin；客戶提交使用獨立碼，不附客服憑證。
- 移除瀏覽器 HTTP Basic challenge，保留明確 Basic 登入驗證和後端 API 驗證；不以原生瀏覽器驗證提示代替應用程式登入。
- 公開表單只建案，不觸發付費 AI；客服按一次「產生 AI 建議」。客服手動建案原本的成功後自動 AI 保留。
- 人工編輯在送出前只存工作階段，刷新會遺失，dirty guard 保留；模擬發送成功後才持久化並結案。
- v3 預設關閉，v5／quality_review_v1 隔離；未更動評估器、RAG、Embedding、Gold、DB Schema 或真正 Email。

## 升級 DEMO_READY 的必要證據

1. 新授權下完成目前版本至少一筆真正 AI/RAG 全鏈驗收，確認當次 Ticket／Run／Draft／引用歸屬。
2. 對政策正常、個案待查、知識不足三種情境核對模型輸出；未執行情境如實標記。
3. 首次操作真人可完成填表到模擬發送，沒有需要開發者介入的阻斷問題。
4. 發表當天以 [DEMO_PREFLIGHT.md](DEMO_PREFLIGHT.md) 重新檢查展示服務。驗收工具的獨立服務成功不代表既有 8000 程序已載入新程式。
