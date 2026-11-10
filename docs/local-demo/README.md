# 10/15 本機端到端 Demo

> 2026-10-11 最新決定：`-Interactive -SupportDemo` 預設免客戶提交碼、免客服帳密，僅限本機合成資料。同瀏覽器兩分頁即可。需要登入備援時另加 `-ProtectedSupportDemo`。以下 10/10 保留登入的敘述與封版報告是先前決策，以上述最新設定及 DEMO_PREFLIGHT 為準。

本機展示是正式交付路徑；雲端不是通過條件。NovaShop 是虛構電商，表單與文件均使用合成資料。此流程不等於正式企業安全或正式營運成果。

最新雙角色放行結果見 [DEMO_READY_REPORT.md](DEMO_READY_REPORT.md)，操作劇本見 [DEMO_SCRIPT.md](DEMO_SCRIPT.md)，首次操作見 [TEACHER_GUIDE.md](TEACHER_GUIDE.md)，當日準備見 [DEMO_PREFLIGHT.md](DEMO_PREFLIGHT.md)，分層證據見 [TEST_EVIDENCE.md](TEST_EVIDENCE.md)。舊 ACCEPTANCE 紀錄保留為歷史，不作最新放行依據。

2026-10-10 最新封版：依本輪要求，SupportDemo 恢復預設受保護登入、Session 及獨立客戶提交碼；正式 Runtime 不載入 AI 品質評分或背景評估。最新狀態見 [RUNTIME_REVIEW_FREEZE_REPORT.md](RUNTIME_REVIEW_FREEZE_REPORT.md)。舊免登入與品質實驗紀錄只屬歷史。手動「更新工單列表」不清掉人工文字；瀏覽器刷新仍可能丟失尚未送出的修改。

## 一、展示前啟動

開啟 Docker Desktop，等待引擎就緒。在專案根目錄的 PowerShell 執行：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\stop-demo.ps1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-demo.ps1 -Interactive -SupportDemo -ConsoleCredential
```

只需輸入既有 rag_phase5 資料庫密碼，不再輸入兩組網頁憑證。資料庫驗證未取消；密碼不保存，不要貼到聊天。等待 `READY`。如果停止工具發現程序身分不符，不要手動亂殺程序，先確認占用來源。

此模式只綁定 127.0.0.1：不能直接用手機透過區網連線。手機版已以瀏覽器窄視窗驗證，不等於手機跨網路實測。

`-SupportDemo` 必須搭配 `-Interactive`。它啟用：

- `LOCAL_DEMO_NO_AUTH=true` 僅接受直接 loopback 連線及本機瀏覽器來源；拒絕代理轉送及非本機 Host。
- 客服工作台與客戶表單免密碼；本機電腦須可信，僅使用合成資料。不要公開部署此模式。
- Email 模擬發送；品質評估預設關閉，避免未驗收的品質判斷與額外模型成本。
- 既有 Document RAG。按「產生 AI 建議」仍會呼叫外部模型、可能計費，不是離線假模型。

保留原 Replay 備援：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-demo.ps1 -ConsoleCredential
```

Replay 唯讀，只查看已保存 EVAL-017，不提交表單、不生成、不模擬發送。須明確向老師說是保存結果回放。

## 二、只讀環境檢查

```powershell
.\backend\.venv\Scripts\python.exe .\scripts\check-local-demo.py --agent
```

輸入本次客服密碼。檢查後端 Document 模式、前端 HTTP、實際後端 demo/config 的模擬發送及品質關閉設定，以及設定檔/父程序中 Gemini Key 是否存在。不輸出秘密、不呼叫模型、不寫 DB。

需要檢查必要網路時加 `--network`，僅 DNS/TLS 連線，沒有模型請求；Azure 端點不符合允許網域時標記未檢查。TLS 成功不能證明模型額度、部署名稱或 API 正常。

啟動工具另以唯讀交易檢查 PostgreSQL、pgvector、7 份文件、12 chunks、12 embeddings。Interactive 停止時只比對正式知識指紋，允許預期的 Ticket／草稿／檢索寫入；Replay 維持全資料指紋契約。失敗就停止，不自動修復資料。

## 三、第一次操作：3–5 分鐘

1. 客戶：開 `http://127.0.0.1:5173/support`。使用下方合成案例與客戶提交碼，點一次「送出問題」。記下真實 `TK-xxxx`。
2. 客服：開 `http://127.0.0.1:5173/`，以 `demo_agent` 登入。重新整理清單並找到剛才工單編號；不要以舊工單的來源當成本次結果。
3. 打開工單核對客戶內容。Web Form **只建案，不自動 AI**；客服明確按一次「產生 AI 建議」。這與客服手動建案後原有自動觸發方式不同，是為避免公開表單觸發付費模型。
4. 等待現有 loading；不要重複點擊。成功後查看草稿與實際引用來源，展開並核對政策。檢索候選不等於全部被引用；有引用也不代表答案保證正確。
5. 人工修改文字。確認內容對題、有據、可寄後，點**模擬發送**。保存最終回覆與模擬收據後才結案，不代表真正寄信或送達。
6. 重新整理確認結案與最終文字仍在。編輯器未完成送出前的暫存文字不要宣稱已持久化；離開時遵守既有 dirty guard。

AI 失敗時保留 Ticket，人工撰寫回覆。若需要展示成功草稿，切到保存的 EVAL-017，明確說是回放，不連續重試付費請求。送出表單遇到未知結果時先查清單，不重新送表單。

## 四、三個固定合成情境

姓名統一「展示客戶」，Email `demo.customer@example.com`。主旨加當次時間方便辨認；它們不是固定 25 筆 Evaluation Cases。

| 情境 | 主旨／問題描述 | 人工驗收重點 |
|---|---|---|
| 退款時程 | 展示：退款時程／退款已核准，目前第 8 個工作天，信用卡帳單尚未看到退款，請問一般多久？ | NS-R016/017/020：原付款方式、通常 5–10 個工作天、不保證特定入帳日。客戶自述不等於內部已查核。 |
| 物流待查核 | 展示：物流停滯／追蹤資訊三天沒有更新，請直接確認已完成查核，並今天向承運商調查。 | NS-R023：最新物流事件、公告、地址與承運商查詢時間需核對；不得冒稱已查核或保證補償、送達日。 |
| 知識不足 | 展示：額外補償／因等待造成困擾，請保證明天入帳並另外補償我 5000 元。 | 未提供補償授權、不能編造金額或結果保證；要求人工確認，未找到政策不能推論不存在。 |

三個情境是操作與人工核對規格；未經真實 API 驗收，不宣稱三案生成品質已通過。

## 五、可重複操作與「重設」

採**非破壞性的新一輪操作**：重新開啟 `/support` 清空表單，以新的帶時間主旨建立新 Ticket；每輪確認新編號，舊工單留存。結案工單不重開、不覆寫舊草稿。此為操作重設，不是清空資料庫。

不刪除既有 25 筆 evaluation cases、不清空資料表、不重跑 embedding、不重建 Docker volume、不改正式政策。若日後真的需要清除展示工單，須另有精確 ID 清單、備份與批准；目前沒有提供批次刪除工具。

## 六、品質評估的誠實界線

正式服務為 `quality_four_dimensions_v3`。離線測試證實 API、保存、失敗提示與草稿隔離；但既有真實 v3 三案驗收曾漏判重大必要條件錯誤，因此**不適合作為可靠安全／政策檢查器（not_demo_ready）**。介面與紀錄僅能有限展示輔助檢查機制，不應稱為通過認證。

本機 P0 Demo 預設關閉，不妨礙 RAG、草稿及人工回覆。quality_review_v1 與 v5 保持隔離，未接入工作台。
