# quality_review_v1 隔離實作報告
日期：2026-10-09。完成範圍：架構診斷、系統設計、隔離引擎、固定案例與離線回歸。
**不代表已通過真實模型語義驗收；未替換正式 v3。**

## 1. 實際新增檔案
| 路徑 | 用途 |
|---|---|
| backend/quality_review/rubric_v1.json | 版本化六題、適用條件、證據種類、critical、維度與門檻 |
| backend/quality_review/cases_v1.json | 14個事前 Criterion Gold；原兩案引用原內容，其他明確合成 |
| backend/quality_review/fixtures.py | 凍結輸入讀取、合成可信事件與獨立 Gold 比較；不進正式路徑 |
| backend/services/quality_review_contracts.py | 模型最小選取契約、後端完整輸出 |
| backend/services/quality_review_service.py | 一次注入 callback、結構／證據驗證、風險與指標彙整 |
| backend/tests/test_quality_review.py | 37個離線測試（其中一項含14個固定 Fake 子案例） |
| docs/quality-review/SYSTEM_DESIGN.md | 診斷、模組、證據、API／DB／任務整合提案與安全邊界 |
| docs/quality-review/RUBRIC_SPEC.md | 判準、狀態優先順序、指標與跨產業邊界 |
| docs/quality-review/TEST_PLAN.md | 固定案例、分層驗收與未授權的三案計畫 |
| docs/quality-review/IMPLEMENTATION_REPORT.md | 本報告 |
| docs/quality-review/baseline_hashes.json | 實作前既有重要檔案及歷史結果雜湊 |
| docs/quality-review/provider_schema.json | 原案例1的受限模型 JSON Schema 範例 |
| docs/quality-review/result_schema.json | 後端完整結果 JSON Schema |
| docs/quality-review/example_fake_result.json | QR-002 Fake 輸出範例；時間／UUID為展示值，不是真實模型紀錄 |

沒有修改任何本輪前既有檔案。工作目錄原本已存在大量 modified/untracked 文件，全部保留；不能將整份 git status 當成這輪修改。
本輪不新增依賴、不修改 v3/v5、原 Gold、canonical、資料庫、工單／Send／RAG／前端；無 commit/push/deploy。

## 2. 已實作的架構變化
- 模型只有六個權威 criterion verdict，不再輸出四維度 verdict、critical、severity、分數或額外問題清單。
- Python驗證題目唯一性、完整性、受限來源與角色、原稿 span、input hash、missing information 與適用狀態。
- Python產生 findings、四維度題號參照、overall_status 與指標。critical uncertain 不安全；低可判定／低覆蓋不產生漂亮分數。
- Q2無紀錄只能 uncertain；可信紀錄反駁才 fail。Q3/Q4對明確條件及承諾作不同檢查，不把「未能證實操作」偷換成「操作沒發生」。
- v3/v5繼續存在；新引擎沒有路由、預設SDK、背景工作或寄信權限。回傳可序列化結果，但不自動保存。

## 3. 驗證紀錄
| 項目 | 結果／限制 |
|---|---|
| 專項離線 | 37/37 PASS，0 failures/errors |
| 完整後端離線回歸 | 最終檔案 397/397 PASS，0 failures/errors，22.377秒 |
| 14個固定 Fake 子案例 | 格式、來源、彙整與預期機械檢查通過；不是14個真人／模型語義成功 |
| 舊程式／Gold／canonical／歷史基準 | baseline中每一項雜湊一致 |
| git diff --check（repo既有設定） | PASS；僅既有 LF/CRLF 提示 |
| 新增檔案尾端空白掃描 | 無匹配 |
| 新增範圍常見key／含密碼DB URL模式掃描 | 無匹配；模式掃描不是完整秘密鑑識 |
| 真實Azure/Gemini／Embedding | 0次 |
| 真實PostgreSQL／Migration | 未執行 |
| 雲端、前端／主管新UI | 未執行、未新增 |
| 真實模型語義驗收 | NOT RUN，不能宣稱案例1/2已修好 |

完整測試先在受限環境無輸出，另以同一個封鎖外網的run_offline入口在本機完成回歸；已取消原先無輸出的自身測試程序。測試日誌的SMTP／模型成功是既有Fake測試，不代表真實寄送。
另試 core.autocrlf=false 的檢查會把既有CRLF誤作尾空白；未改原檔，回到專案既有Git設定檢查PASS。此結果未用來宣稱清除了原有工作目錄內容。

## 4. 五角度審查
| 角度 | 本輪改善 | 尚未能保證 |
|---|---|---|
| 客服主管 | 可追到題目、原文句子、政策／事實及缺漏；不是只看平均分 | 尚無正式新頁面／統計，需後續批准整合 |
| AI評估 | 明確區分一般政策、已操作、未來承諾，重要未知不被pass抵銷 | 合法但不相關來源仍可能被模型選入；只有真人語義驗收能核對 |
| 系統架構 | 六題只判一次；維度參照、不新增四套裁決或issue list | Q3/Q4可對同一句給不同問題判定；不能宣稱完全無重疊 |
| QA | 逐題Gold／來源／狀態可獨立比對；全部unknown不算成功檢出 | 新Gold尚需owner獨立覆核，不是已核准業務真相 |
| 專題評審 | 可解釋「具體檢查→證據→風險→管理視角」 | 尚不能現場宣稱新引擎自動持久化、UI整合或跨產業可靠 |

**不是把四維度改名為六題。** 真正改變在權威判定粒度與責任：模型不再重做管理維度判斷；critical、維度及findings由設定／Python推導。語義負擔未消失，政策適用性仍需實測。

## 5. 未完成、阻礙與正式整合門檻
1. 新rubric與Criterion Gold是提案，需owner／熟悉政策的人逐案確認。
2. 尚無新引擎專用的真實SDK adapter／受控執行器；callback邊界已可測，必須先補小型離線測試的adapter，處理refusal、finish_reason、usage及timeout，不能直接沿用InternalReply契約。
3. 尚未驗證模型對六題適用性、理由與政策選取的能力；也未證明注入抵抗或跨產業可靠性。
4. 現有F是可信呼叫者文字；正式loader需真實業務紀錄ID／版本／歸屬證明，不得讓前端填F。本輪只有合成資料。
5. DB結果持久化、任務去重／恢復、v3/v1版本分流與前端adapter都只有設計，未實作。既有v3 worker不可直接餵v1結果。
6. RetrievalRun可能缺政策；目前保守回報unknown，不新增第二套RAG。完整政策coverage仍未知。

## 6. 下一步及最小授權
最重要的一步是**固定三案的受控語義驗收準備**：先由owner覆核新Gold，補獨立SDK adapter與離線測試，再另取得新的「最多三次、每案一次、任何重大錯誤立即停止、不重試、不fallback」授權。
順序：QR-002重大操作承諾 → QR-001正常政策 → QR-010資訊不足；不觸發Embedding／草稿生成／工單寫入／寄送。
使用同一Azure mini部署與API真實模型名稱，保留所有hash與版本、合法結構、政策選取、usage、延遲、人工核對結論。未取得新授權前不能執行。
是否能現在直接呼叫模型：**不可以**，仍需Gold核准、受控SDK入口的離線驗證及新費用授權。
是否完成本輪隔離引擎與離線階段：**是**。
是否可替換正式v3：**否**。
10/15前只在必要語義門檻與整合批准後再考慮接入；若未達標，保留既有工單／人工核對作為Demo，不把新設計當成熟品質認證。
