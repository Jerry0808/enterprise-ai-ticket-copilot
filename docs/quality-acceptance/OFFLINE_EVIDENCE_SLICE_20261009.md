# 品質評估：離線證據核心縱切驗收

日期2026-10-09。owner批准實作後，先完成設計所推薦的第一階段，不延伸到付費呼叫、DB migration、正式worker／API／UI。這不是Azure語義驗收，也不是品質評估系統全面完成。

## 實作入口

| 檔案 | 入口與責任 |
|---|---|
| `backend/services/quality_contracts.py` | frozen Pydantic bundle／check／prerequisite／result；`summarize_checks()`純計算 |
| `backend/services/quality_context_service.py` | `build_evidence_bundle()`歸屬、現有PII、不可變副本、SHA256；`validate_bundle()`重新驗證 |
| `backend/services/quality_evidence_service.py` | `review_response_schema()`本request ID enum；`validate_review()`角色／前提／issue；`review_with_fake_provider()`單次注入Fake，無SDK/defaultprovider |
| `backend/tests/test_quality_evidence.py` | 原三案的離線縱切與邊界／狀態矩陣 |

```text
TicketSnapshot＋DraftSnapshot＋RetrievalSnapshot＋測試RiskProfile
→ PII處理／歸屬檢查
→ Frozen EvidenceBundle（含input_hash）
→ Fake回傳主張／規則前提／證據ID
→ 嚴格驗證與原文還原
→ 四維度、分數、覆蓋率、疑似重大風險
```

沒有產品route或worker import這三個新模組；正式流程仍使用現有v3。沒有SQL讀寫、無金鑰讀取、無Azure／Gemini SDK建立、無自動重試／fallback。Fake callback由測試注入；此函式不是隔離任意惡意Python的sandbox，外部網路禁用由離線runner提供。

## 三個核心情境（全部為Fake預定判斷）

1. **正確退款**：直接讀凍結的原case與canonical全文；分別還原NS-R016原付款方式、017時程、020不保證日期。預定pass判斷可通過結構檢查，結果no_obvious_issue、仍requires_human_review。
2. **物流條件跳躍**：預定check引用NS-R023原文、把查核前提標not_established、沒有可信操作fact；可保存為單一primary missing_condition、疑似重大風險。若Fake改成「已確認」卻選客戶陳述／草稿／政策作操作證明，validator拒絕。這不代表真實模型已能識別或正確分類此句。
3. **無來源保守答覆**：F／R uncertain，A／U pass，score100、coverage50、needs_confirmation，不認證政策、不捏造來源。

新rubric的主要缺陷歸屬可避免同一issue重複扣維度；原v2 gold檔完全未改，也沒有宣稱新Fake結果符合舊案要求的多維度fail。原14案計畫仍需人工gold審閱，不因這三案Fake通過就算14案語義驗收。

## 防護與已知界線

- 客戶陳述C、草稿D、企業規則G／V、可信內部事實F分開。verified_fact只有可信server caller可以提供；目前沒有DB loader／身分驗證，**不得把此builder直接暴露給前端**。
- frozen tuple／Pydantic與input_hash防止意外修改並綁定回應；hash不是簽章，也不證明政策版本真的經企業核准。
- source_metadata不列為可選政策span；選來源ID必須對上原文，無來源事實／規則只能uncertain。模型若把一段無關的實質政策誤判支持，仍可能通過：語意不是ID驗證可解決。
- policy prerequisite為established必須選實際F角色；未確認前提不能配pass。不會從草稿自述自動建立F。
- 來源全文按paragraph提供；當前pilot使用整份客戶問題／草稿span，沒有完整重要主張抽取與召回保障。真實語義階段仍需檢查是否漏列主張／前提。
- issue_id只能有一個primarycheck，重複issue拒絕而非默默吞掉；換兩個不同ID描述同一語意問題仍需人工／模型校準，不能宣稱完全解決語意去重。
- riskprofile為**合成契約測試設定**，不是owner核准正式企業riskprofile。未核准profile強制needs_confirmation；重大風險旗標不是已確認損失。
- 維度coverage不是政策全集／主張coverage；另外回傳unresolved_check_count，避免一維度已有fail就隱藏其中未知check。
- 真實DB內容／run歷史快照、approvedsection選取、逐attempt保存、主管統計、前端更新都尚未接入；本原型不修復歷史來源漂移。

## 本輪驗證

| 項目 | 結果 |
|---|---|
| 聚焦離線測試 | 28/28 PASS；其中一項涵蓋256種四維度組合，不另冒稱256個獨立test |
| 完整後端離線回歸 | 329/329 PASS，35.806秒；正式AI／Email均為測試替身 |
| 受限環境首次完整回歸 | 無輸出停滯，停止自己測試程序；允許Windows本機loopback後重跑通過。runner仍阻擋非loopback |
| npm run lint | PASS |
| npm run build | PASS |
| 真實模型呼叫 | 0；沒有新增付費授權的使用 |
| 真實PostgreSQL／雲端／瀏覽器E2E | 本輪未執行；無前端或DB整合變更 |

原case檔SHA256：`20015c84742a5ed32bb45331095bff1fc304ac5fd5343ae8424d90b2bf269f8d`。
canonical SHA256：`443cbb39a9f8fd6be11e9dd9df8b78e706909b3403d0859c0c58e5c4fe59fcdc`。
沒有改原gold／canonical／RAG／生成Prompt／DBSchema／Send／Resolve，也沒有commit／push。

重現聚焦測試（從backend，無需填憑證）：

```powershell
.\.venv\Scripts\python.exe -B tests/run_offline.py test_quality_evidence.py
```

結論：離線契約與計算縱切已可驗證；**真實模型是否能正確產生checks仍未驗證**。不要因Fake全部pass，就啟用正式v4 worker或把畫面稱為可靠品質認證。
