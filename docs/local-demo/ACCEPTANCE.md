# 本機 Demo 驗收紀錄 — 2026-10-09

> 歷史紀錄：以下保留本次雙角色改善前的狀態。最新結果（TK-0033～0035、Session、人工模擬發送、480/65回歸）以 [DEMO_READY_REPORT.md](DEMO_READY_REPORT.md) 與 [TEST_EVIDENCE.md](TEST_EVIDENCE.md) 為準。

## 結論

Web Form 已真實建立 TK-0032，並在實際客服工作台讀到相同案件。完整「新 Ticket → 真實 RAG／模型 → 人工修改 → 模擬發送」尚未實測，不宣稱整條 Golden Path 已通過。此次付費 AI 呼叫 **0 次**。

## 真實本機資料與畫面

- 使用者自行啟動 Interactive，實際設定 demo Email、停用品質評估與表單提交碼；使用者自行在 `/support` 提交一筆合成問題。
- 新的後端 `/tickets` HTTP 讀取確認 TK-0032，主旨「Web Form 本機驗收」、channel `web form`、status `open`、created_at `2026-10-09T13:03:57.738413Z`。
- 再次讀取仍存在，草稿與 RetrievalRun 均空：不是假收據，也沒有由表單自動呼叫 AI。
- 真實 Chrome 開啟 `/tickets/32`，確認相同主旨與客戶問題；截圖 `artifacts/support-form/live-TK0032-workspace.png`。本步沒有生成、寄信或結案。
- 實際 localhost health：Document 模式、前端 200；demo/config：email_mode=demo、quality_enabled=false。
- 環境檢查工具 pass，Gemini DNS/TLS pass；只是連線可達，不代表額度與模型可用。
- 本次沒有另做直接 SQL 查詢。資料保存證據為既有 Document／PostgreSQL 後端的新 HTTP 請求及真實工作台讀取，不冒充直接 SQL 驗證。

## 離線與瀏覽器回歸

| 類型 | 結果 | 證據界線 |
|---|---|---|
| 完整後端 | 471/471 | `backend` 目錄執行 `tests/run_offline.py`，封鎖非 loopback socket；含 10 筆新 support API 測試，使用臨時 SQLite 與 Fake 模型，不是正式 PostgreSQL／模型驗收。 |
| 完整前端 | 64/64 | Chrome + 隔離 Mock HTTP／靜態呈現；按檔案順序執行以避免 Vite 快取競爭。含 6 筆新表單測試。 |
| 展示既有檢查 | 7/7 | 唯讀 corpus fingerprint、UTF-8 HTTP 及錯誤拒絕。 |
| 新環境檢查工具 | 3/3 | Fake HTTP/TLS；錯誤不洩漏敏感內容，任意外部端點不被查詢。 |
| 啟停工具 | PASS | PowerShell 語法、父子程序身分、拒絕無關 listener、只清理測試自建程序、重複停止。第一次程序清理受環境阻礙，重跑通過；未藉此停止現有展示。 |
| lint / build / diff check | PASS | TypeScript、生產建置、ESLint；行尾 CRLF 提示不是失敗。 |
| 針對本次檔案的秘密樣式掃描 | 無命中 | Google key／OpenAI key／private-key 常見樣式；不是整個倉庫的完整資安認證。 |

第一次後端回歸從根目錄執行遇到既有子程序 import 路徑問題；從文件規定的 backend 目錄重跑。另一次子程序被執行環境終止；沒有其他測試中斷的完整重跑 471/471 通過。沒有刪測試或放寬語義判準。

新增入口路由使隔離期 main.py 的整檔雜湊守衛失敗；保留原 `docs/quality-review/baseline_hashes.json`，以 `change_manifest.json` 精確記錄本次主入口新雜湊及授權理由。其他受保護的評估引擎、歷史、Gold、canonical 文件仍按原雜湊檢查。

## v3 可用性

正式版本為 `quality_four_dimensions_v3`。保存與前端失敗／歷史版本處理有離線測試證據；`docs/quality-acceptance/RESULTS_V3_20261009.md` 保存的三次 nano 真實驗收顯示案例 2 漏判重大條件跳躍。因此：

- 作為可靠安全／政策預檢：**not_demo_ready**。
- 作為非保證的輔助檢查機制展示：僅 **demo_ready_with_limitations**，不得把分數稱為回答正確率或可安全發送認證。
- P0 Demo 預設關閉。不改 v3、v5 或 quality_review_v1，不新呼叫模型去補成績。

## 尚未驗證／下一個最小動作

1. 新 `-Interactive -SupportDemo` 的完整啟動、兩組憑證與實際客服登入：需使用者在終端輸入秘密並重啟，不能沿用先前手動 READY 當作這個新模式驗收。
2. TK-0032 或另一張明確指定新工單的真實模型全流程：需新的受控 API 授權。此任務只用 Fake 證明路由、持久化與現有 workflow 串接，不代表模型生成已通過。
3. 正式 PostgreSQL 上的人工修改／模擬發送持久化：目前以隔離 DB 與前端 Mock 驗證；未向真實 TK-0032 發送或結案。
4. 新安全模式啟動後的實際 Replay 切換及停止後 corpus 指紋：工具回歸已通過，完整雙模式切換尚未重跑。不得先改 `.env` 永久開啟寫入或清空資料來過驗收。

## 變更範圍

- Web Form：`src/components/SupportPage.tsx`、`src/main.tsx`、局部 `src/styles.css`。
- 後端 intake 與既有保存重用：`backend/support_api.py`、`backend/services/ticket_creation_service.py`、`backend/main.py`。
- opt-in 本機保護：`backend/services/demo_access_service.py`。
- 啟動／檢查：`scripts/start-demo.ps1`、`scripts/demo-common.ps1`、`scripts/check-local-demo.py`。
- 測試：`backend/tests/test_support_api.py`、`backend/tests/test_quality_review.py` 的顯式 main 雜湊修訂、`tests/frontend/support-interaction.test.mjs`、`scripts/test_local_demo_check.py`。
- 文件：本目錄與 `DEMO_QUICK_START.md` 的本機優先入口。

沒有 schema migration、RAG／embedding／citation 更動、品質 Prompt／Gold 更動、付費模型呼叫、實際寄信、commit、push 或部署。工作目錄原本的其他大量修改全部保留，不能把整份 git diff 認作本次新改動。
