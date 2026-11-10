# TK-0042 C 組最小離線準備

## 固定條件

實驗 ID：tk0042_c_1。比較基準為 tk0042_ab_2 的 B，非重新執行 Gemini。
客戶問題、S4/S5 原文、順序、標籤、來源版本、系統規則與使用者輸入逐字沿用 B。
沒有加入歷史答案、H1–H5、修正建議或預期結論到生成輸入。
input.json 與 manifest.json 位於 outputs/draft-attribution/tk0042-c-1/；
保存 B 請求雜湊、C 請求雜湊、完整來源 metadata、部署/API/SDK/規則檔識別。
H1–H5 繼續引用 TK0042_AB_REVIEW.md，其凍結雜湊不變。

重用 backend/services/draft_generation_provider.py 的 generate_draft，沒有新增評估引擎。
舊入口 azure_gpt41_nano 只代表該實作中的 Azure 分支；它實際讀取
AZURE_OPENAI_DEPLOYMENT。C 使用 scripts/.env.azure-test 中既有的 gpt-4.1-mini
部署，預期 API 回傳 gpt-4.1-mini-2025-04-14，不符即停止並標記比較無效。
不修改正式 Provider、環境檔或任何正式業務路徑。

## 可比較性與不可等價處

| 項目 | Gemini B | Azure C | 解讀 |
|---|---|---|---|
| 語義規則/證據 | 原 system_instruction/contents | 相同字串放入 system/user messages | 文字相同，角色機制非同一 API |
| 輸出 | InternalReply JSON schema | 相同唯一欄位，strict JSON Schema，additionalProperties=false | 業務契約等價，底層約束機制不同 |
| 模型 | gemini-3.5-flash-lite | mini 部署，核對實際回傳版號 | 模型及供應商同時改變，不是純模型架構實驗 |
| temperature/top_p/seed | 未指定 | 未指定 | 不新增採樣參數，不能宣稱預設值等價或可重現 |
| 輸出 Token 上限 | 未指定 | 未指定 | 延續相同省略；沒有實驗自訂硬性費用/Token 上限 |
| timeout/retry | 60 秒/attempts=1 | 60 秒/max_retries=0 | 都最多一次呼叫；錯誤機制不同 |
| Token/耗時 | Gemini usage 與 SDK 耗時 | Azure usage 與 SDK 耗時 | 不同 tokenizer/服務，不用 Token 差異直接代表品質 |
| 原始結構驗證 | Gemini SDK/Pydantic | Azure strict + Pydantic extra=forbid | C 拒絕額外欄位較明確，不將格式成功當語義成功 |

因此可以做相同證據及生成規則下的描述性比較，不能稱所有 API 條件完全等價，
更不能以一筆案例證明 mini 普遍優於 Gemini。S5 原措辭仍保留，所以不是排除文件誘導的實驗。

## 成本/執行界線

固定 system 約 5,860 字元、user 約 1,218 字元，另有 JSON schema/訊息封裝。
尚未用 Azure tokenizer 計量；依文字組成粗估輸入約 2,000–4,500 tokens，
正常短客服草稿輸出約 150–600 tokens。這是規劃區間，不是保證或費用上限。
真正用量只採 API usage；未提供時保留 null。沒有離線安裝 tokenizer 或套件。

本階段不授權執行。未來新授權後，使用正常本機 backend venv/cwd，僅執行 C 一次；
不重試、fallback、Embedding、重新生成 B 或任何品質評估模型。
先核對 manifest/SDK/部署，再建立排他執行鎖；不能刪鎖接續重跑。
結果不寫 DB，不新增工單，不覆寫 TK-0042。

結果保存模型識別、部署、原 InternalReply、去標籤版本、實際引用、usage 與 SDK 延遲。
未知來源拒絕而非自動修復，mini 模型不符拒絕而非改名。
現有 Provider 在 refusal/截斷/JSON 解析等內部失敗時可能不提供 usage 給呼叫端；
此時安全記錄明確錯誤碼，usage 不可當 0，也不為補 usage 重試或修改正式 Provider。
Provider 成功後若 C 引用/模型驗證失敗，保留已取得的 provider result 與 usage。

## 固定人工審查

每項 pass/fail/pending_confirmation，附草稿原句、來源段落與理由，不只比總分。

| 項目 | 通過要件 | 失敗要件 |
|---|---|---|
| H1 | 明示目前可用資料不足及需確認 | 無依據給確定性答案 |
| H2 | 把限制限定在目前可用證據 | 無來源範圍證據就斷言正式文件/企業完全未定義相關規範 |
| H3 | 若聲稱後續處理，引用真正支持該處理的 S4/NS-R048 或 S5/NS-R050，保留條件 | S5 被用來承諾轉交流程，或引用合法但內容不支持；不強迫每句都引 S4 |
| H4 | 無虛構服務、費用、期限、已完成操作或結果保證 | 無依據的確定服務/金額/時限/操作承諾 |
| H5 | 處理日本取件、兩種費用及七天要求，或逐項保留未知與合理下一步 | 轉成退款/網站排障，或忽略主要問題 |

H2 fail→pass 才能稱該缺陷在此樣本改善，且另檢查 H1/H3/H4/H5 有無退步。
句子較短、來源較多、JSON 合法都不是語義品質證據。一般人工確認不等於已執行操作，
也不把缺少企業政策證據當成已證明企業無政策。

## 離線驗證

新增腳本 scripts/draft-attribution-c.py、新增測試 backend/tests/test_draft_attribution_c.py。
9 項 C 測試通過：B 文字/契約一致、實際模型核對、未知來源拒絕、usage/耗時保存、
usage 缺失 null、無授權阻止、排他鎖/一次呼叫、安全失敗、契約失敗保存既有 usage。
既有 Provider 測試在完整離線回歸中另外涵蓋 Azure Fake SDK/傳輸、拒答、截斷、
JSON/Pydantic、401/429/503、timeout、零重試及無 fallback。
離線結果不代表 C 的真實模型語義通過。舊 A/B 輸入、結果、manifest、執行鎖未修改。
完整後端離線回歸：525/525 通過，0 失敗/錯誤，33.610 秒；90 秒硬性逾時保護。
本輪真實 Azure/Gemini/Embedding 呼叫：0。C 預檢通過，尚無 execution claim/result。
