# 單一 ngrok HTTPS 展示：連線修正與安全限制

2026-10-15。本次不修改 FastAPI、RAG、生成、資料庫或工單邏輯。

## 原因

1. 執行中的前端 VITE_API_BASE_URL 是 http://127.0.0.1:8000。手機的 localhost 不是展示電腦。
2. 舊 Vite proxy 使用 /tickets、/support，與 SPA 頁面路由衝突。
3. 現有後端 /health 顯示 database_ready=true、email_mode=demo、access_required=false、local_no_auth=true。本機免登入模式不能公開。
4. 公開瀏覽器另觀察到 ERR_NGROK_8012：上游 localhost:5173 解析為 [::1]:5173，與 IPv4-only 的展示伺服器不符。

## 修正

- 前端開發模式預設 /api；公開頁面若收到過時的 localhost API override，改用該頁同源 /api。
- start-demo.ps1 的前端 API 設定改為 /api。
- Vite 只代理 /api，去除此前綴後轉到 127.0.0.1:8000，保留 Host、Origin、Authorization、Cookie；不將公開來源偽裝成本機來源。
- 明確允許 relish-overreach-voting.ngrok-free.dev；不使用 allowedHosts:true 或 CORS 通配符。
- 公開 API 在代理前唯讀確認後端已啟用 access_required、已關閉 local_no_auth，且僅模擬寄送；不能確認時回 403。真正身分驗證仍由既有 FastAPI middleware 負責。
- 公開網域的登入 Cookie 加上 Secure。沒有新增密碼或把密碼寫入前端。
- 這是 Vite dev server 的暫時展示代理；production build/preview 本身不包含此代理。

## 受保護啟動（由擁有者輸入憑證）

先停止既有展示，再在相同 PowerShell 設定明確來源並啟動既有受保護模式：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\stop-demo.ps1
$env:CORS_ORIGINS='http://127.0.0.1:5173,http://localhost:5173,https://relish-overreach-voting.ngrok-free.dev'
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-demo.ps1 -Interactive -SupportDemo -ProtectedSupportDemo -ConsoleCredential
```

隱藏輸入不同的表單提交碼與客服密碼（各至少 16 字元），以及 DB 密碼。不貼到聊天、不放入網址。
等待 READY。客服帳號 demo_agent；客戶表單需要獨立提交碼。
不要使用單純免登入 SupportDemo 公開工單資料。

ngrok 上游必須指定 `http://127.0.0.1:5173`，不是 localhost，也不是 8000。停止原 ngrok tunnel 後，在原本可執行 ngrok 的終端沿用同一個已分配公開網址、將上游改為該 IPv4 位址。不要建立第二個後端 tunnel。

## 驗收狀態

- 真實本機 /health：PostgreSQL ready，document RAG，demo email，品質評估關閉。
- 真實本機 /api/tickets：HTTP 200，54 張工單、25 筆有保存草稿（僅記錄數量，不輸出客戶資料）。
- 本機瀏覽器 /tickets：顯示 54 張工單、TK-0054 保存回覆及 2 筆引用；沒有觸發生成。
- 公開 root：曾取得 HTTP 200，瀏覽器可顯示 React；公開 /api/tickets 回 403，符合目前未啟用存取保護的拒絕行為。
- 公開 /support：最初觀察到 ngrok IPv6 上游 ERR_NGROK_8012；擁有者重啟後重驗 HTTP 200，實際瀏覽器已顯示完整表單與展示提交碼欄位。
- 新增 6 項離線 API/proxy 測試通過；TypeScript + production build 通過；變更檔案 ESLint 通過。
- 額外 presentation/support 回歸未完成；presentation 定時 60 秒仍卡在 Vite optimizer/SSR 準備而失敗，不列 PASS。測試與展示共用依賴快取後觀察到 lucide-react 回 504 Outdated Optimize Dep；停止測試並重載 Vite 後該模組 HTTP 200，本機/公開表單恢復渲染。本輪未修改既有測試預期。
- 擁有者依上述命令回覆 READY；重新檢查 /health 已為 access_required=true、local_no_auth=false。公開 /api/tickets 及 /api/demo/session 未登入均回 401。
- 公開實際瀏覽器 /tickets 顯示登入表單，不直接顯示工單。擁有者回報登入已可使用（使用者回報證據，非代理自行登入）。
- 登入後公開工單/草稿內容、刷新維持登入、登出及手機實機完整驗收仍需擁有者確認。
- 本輪沒有建立工單、寄信、呼叫 Gemini/Azure/Embedding；因此沒有以真實建案宣稱 Web Form 全流程通過。提交成功會自動呼叫 Gemini，需另行確認。

## 展示安全

只展示合成資料。僅向指定老師提供客服密碼；提交碼不能與客服密碼相同，不能寫在投影片或前端程式。既有表單每分鐘最多 5 次的單程序限流仍保留，但不是嚴格總費用上限。不要把此設定宣稱正式公網部署；展示完立即停止 ngrok。若要公開給不特定訪客，需再加入口身分限制與總呼叫預算；本次未建置此類正式營運保護。

## 回到原本本機 Demo

先正常停止，再移除本次 PowerShell 的來源覆寫並使用原命令；停止 ngrok，保留本機免登入模式只供本機操作。

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\stop-demo.ps1
Remove-Item Env:CORS_ORIGINS -ErrorAction SilentlyContinue
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-demo.ps1 -Interactive -SupportDemo -ConsoleCredential
```

不需要還原程式或資料庫。既有 /api 代理同樣支援本機。
