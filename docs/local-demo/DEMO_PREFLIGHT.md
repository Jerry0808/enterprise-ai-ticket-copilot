# 發表當天啟動與復原清單

## 啟動

在專案根目錄 PowerShell：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\stop-demo.ps1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-demo.ps1 -Interactive -SupportDemo -ConsoleCredential
```

2026-10-11 依使用者最新決定：SupportDemo 預設本機免客服登入、免表單提交碼；只在啟動時隱藏輸入 DB 密碼，不保存密碼。同模式已就緒服務再次 start 可沿用；舊受保護模式須先 stop 再 start。需要登入備援時加 `-ProtectedSupportDemo`。等待 READY，不要搶先開模型操作。

新版 SupportDemo 設定 `AUTO_DRAFT_ON_CREATE=true`：每筆新 Web Form／客服手動工單保存後會自動呼叫既有模型。未批准付費驗收時不要新增工單；只開頁面或刷新不會呼叫模型。純人工／零模型驗收工具會明確設定此開關為 false。

```powershell
.\backend\.venv\Scripts\python.exe -B .\scripts\check-local-demo.py --network
```

這是唯讀檢查，不產生模型 Token。設定存在、DNS/TLS 成功、真實模型生成成功是三種不同證據，不可混用。

## 展示前勾選

- [ ] `/health` 為 Document 模式、資料庫／pgvector／正式知識檢查成功。
- [ ] Email 模擬模式啟用、品質評估關閉。
- [ ] 客服分頁開 `http://127.0.0.1:5173/`，不需輸入帳密。
- [ ] 客戶分頁開 `http://127.0.0.1:5173/support`，不需提交碼；同瀏覽器兩分頁即可，不強制無痕。
- [ ] 此免登入模式只限本機與合成資料，不提供本機使用者間的權限隔離，不可公開部署。
- [ ] 客服列表無不必要篩選，「更新工單列表」可用。
- [ ] 沒有尚未保存的人工作業；提交碼與客服密碼不在網址、Console 或投影。
- [ ] 模型設定與必要網路檢查完成；真實模型驗收另外有紀錄及授權。
- [ ] 已完成至少一位首次使用者全流程；否則不可宣稱 DEMO_READY。
- [ ] 人工備援、合成案例及老師指南就緒；Replay 清楚標記。

## 復原

| 情況 | 操作 |
|---|---|
| 客服列表找不到剛才工單 | 更新工單列表、清除搜尋／篩選，依主旨與真實編號核對；不再次提交。 |
| 瀏覽器刷新 | 已保存工單／最終回覆從 DB 重新讀取；未送出的人工文字可能遺失，dirty guard 不等於永久保存。 |
| 後端重啟 | 預設免登入模式直接刷新；受保護備援模式才重新登入。已保存工單／草稿仍在 DB，但未完成的自動工作狀態不保證恢復；狀態不明不盲目重跑，可人工處理。 |
| 後端不可用 | 使用既有 stop/start 工具重啟其管理的程序；不接管或停止不明程序，不改 DB 密碼或資料。 |
| AI API 失敗／回應不明 | 保留工單、人工回覆；不要盲目重點以免重複計費。刷新只讀既有資料，不代表重跑成功。 |
| 客戶提交結果不明 | 保留輸入，由客服查主旨／編號確認，再決定是否重送。 |
| 重新演示 | 建新一輪帶時間主旨的合成 Ticket；舊資料保留，不清空資料庫或 Docker volume。 |

目前只綁定 loopback；手機版以窄視窗測試，不代表手機區網可連線。無需公開部署。

`-ProtectedSupportDemo` 明確選用登入與提交碼備援模式。預設免登入只接受直接 loopback 及可信本機 Origin；不適合公開網站，也不防範同一電腦上的其他程式／使用者。
