# 3–5 分鐘 Demo Script

## 0:00–0:35｜問題與定位

「企業客服問題可能從電話、Email、網站表單、即時聊天、社群與 App 訊息進來，容易形成分散流程。這個產品先把不同來源標準化為同一種 Ticket，再用 AI 協助摘要、分類、判斷優先級、找知識與起草回覆；最後決定權仍在客服人員。」

## 0:35–1:05｜Dashboard

開啟儀表板，指出四個指標都來自目前 Ticket 資料：

- 待處理工單：Status = Open。
- 高優先案件：Open 且 Priority = High。
- 已結案：Status = Resolved。
- AI 採用率：使用 AI 草稿的已結案件 ÷ 所有已結案件。

## 1:05–1:45｜建立付款失敗工單

1. 按「建立工單」。
2. 按「填入示範案例」，或輸入王先生案例。
3. 特別指出 Channel 是 `Web Form`，代表來源，不是問題分類。
4. 按「建立並分析」。

## 1:45–2:35｜AI 與 Knowledge

在 Ticket Workspace 說明：

- 左上保留原始客戶訊息。
- Mock AI 產生摘要、`Payment` Category 與 `High` Priority。
- Knowledge Service 取得 `KB-PAY-001 付款失敗排查 SOP`。
- 這是可重現的規則式 mock，不是假裝已連接真正 LLM。

## 2:35–3:25｜Human-in-the-loop

1. 在右側 AI 建議回覆把「可以進一步協助」改為「可以優先協助」。
2. 指出畫面顯示「已偵測到人工修改」。
3. 說明 AI 草稿不會自動傳送，必須由客服按「核准並結案」。
4. 按下按鈕，確認畫面改為「最終回覆」與 `Resolved`。

## 3:25–4:05｜回到列表與結果

1. 按「返回工單列表」。
2. 指出新 Ticket 保留在最上方，狀態為 `Resolved`。
3. 回到儀表板，已結案數會增加。
4. 重新整理頁面，資料仍存在，說明目前使用 localStorage。

## 4:05–4:40｜架構收尾

「現在真正完成的是網站表單輸入、六種 Channel 選擇、統一 Ticket、mock AI、mock Knowledge、人工審核、瀏覽器持久化與衍生指標。Email API、電話 Speech-to-Text、真正 LLM、RAG 與後端資料庫是未來整合，不在本次原型中。」
