# Gold freeze 1：驗證報告

2026-10-09；實際 Azure/Gemini 呼叫 0 次。

| 驗證 | 結果 |
|---|---|
| quality_review 相關離線測試 | 80/80 通過 |
| 完整後端離線回歸 | 440/440 通過，24.655 秒 |
| 新增局部凍結測試 | 8 項 |
| 更新既有校準測試 | 保留全部 12 項，改為驗證核准差異與修改前歷史快照 |
| git diff --check | exit 0；僅既有 LF/CRLF 提示 |
| Gold、來源、輸入及受保護檔案 hash | 通過 |
| 真實模型語義驗收 | 未執行，等待新授權 |
| 雲端／正式 DB／正式工作台驗收 | 本輪不涉及 |

本次相關測試同時保護：
1. 除 QR-005/009 Q6 與 gold_version/status 外，整份 Gold 無其他差異。
2. Q1/Q3 fail、疑似重大風險、人工確認均未放寬。
3. QR-013/014 原始案例不變且排除三案核心。
4. QR-002/001/010 與修改前 Gold 完全一致。
5. 固定來源版本、原文 hash、證據 hash、Gold hash、Prompt/Rubric/輸入/SDK 參數可重現，不建立 SDK。
6. 替換 Gold 為 sentinel 不影響完整模型 request，證明 Gold 不參與模型輸入組裝。
7. 三案預期整體狀態符合既有 Python 彙整規則。
8. 修改其他案例 Gold 不改變三案模型輸入識別。

完整回歸使用 run_offline.py：忽略本機 dotenv、隔離測試資料庫、阻擋非 loopback socket。日誌中的模型/收寄信成功或失敗屬 Fake/Mock 測試，非真實外部呼叫。
測試通過只證明程式/契約/資料流及彙整，不能冒充新引擎語義有效或模型可靠。

## 本輪修改清單

- backend/quality_review/cases_v1.json：兩案核准的 Q6 四欄差異、Gold 版本及局部凍結狀態。
- backend/tests/test_quality_review_calibration.py：原有完整性測試調整為驗證核准後現況；未刪測試或放寬其他檔案保護。
- backend/tests/test_quality_review_gold_freeze.py：8 項核准差異、隔離、答案污染與基準凍結測試。
- docs/quality-review/gold-freeze-1/BEFORE_SNAPSHOT.json：修改前完整 Gold bytes、hash。
- docs/quality-review/gold-freeze-1/CORE_MANIFEST.json：三案固定驗收基準及受保護檔案 hash。
- docs/quality-review/gold-freeze-1/REVIEW_AND_ACCEPTANCE.md：核准理由、待裁決原文、三案成功/失敗規則。
- 本驗證報告。

Rubric、SYSTEM_PROMPT、引擎、Adapter、正式 v3/v5、canonical、原 v2 Gold、RAG、Schema、前端、Send/Resolve 均未修改。保留既有未提交變更，未 commit/push/部署。
已準備進入三案受控真實驗收，但本次沒有付費呼叫授權，故到此停止。
