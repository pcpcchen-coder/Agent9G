# AI 導師會議服務 — 架構與可行方案

> 目標：一個能被邀請進線上會議（先以 Microsoft Teams 為主）的 AI 代理，在會議中**聆聽 → 整理 → 以導師身分提供意見**，會後把成果寫回 George 的 **Nous**，作為 Nous 的延伸。

---

## 1. 整體架構

```
                ┌──────────────── Microsoft Teams 會議 ────────────────┐
                │  與會者語音 / 聊天室        ▲ 導師發言（聊天室 / 語音）│
                └──────┬──────────────────────┼──────────────────────────┘
                       │ 會議機器人以與會者身分入會（可用自己的 Teams 帳號）
                ┌──────▼──────────────────────┴──────┐
                │   ① 會議接入層 MeetingProvider       │  Recall.ai（MVP）
                │   入會 / 離會 / 收逐字稿 / 送訊息 / 播音 │  ↔ 未來：Graph 原生媒體 bot
                └──────┬─────────────────────────────┘
                       │ webhook：transcript.data、chat_message
                ┌──────▼─────────────────────────────┐
                │   ② 語音轉文字 STT                    │  供應商串流辨識（MVP）
                │   已定稿的逐字稿 + 講者標記             │  ↔ 選配：Azure Speech zh-TW
                └──────┬─────────────────────────────┘
                ┌──────▼─────────────────────────────┐        ┌──────────────┐
                │   ③ 導師引擎 MentorEngine (Claude)    │◄───────│ ④ Nous 背景   │
                │   • 喚醒詞 → 立即回答                  │  會前   │ get_context  │
                │   • 每 N 句主動檢查（高門檻 + 冷卻）     │        └──────────────┘
                │   • 滾動會議筆記（結構化輸出）           │        ┌──────────────┐
                └──────┬─────────────────────────────┘  會後   │ ④ Nous 寫回   │
                       │ MentorMessage                  ───────►│ save_meeting │
                ┌──────▼─────────────────────────────┐        └──────────────┘
                │   ⑤ 輸出：聊天室文字 / Azure TTS 語音  │
                └────────────────────────────────────┘
```

程式碼對應：

| 元件 | 檔案 |
|---|---|
| 會議接入抽象 / Recall / 本機模擬 | `mentor_service/meeting/{base,recall,simulator}.py` |
| 導師引擎、Claude 呼叫、提示詞 | `mentor_service/mentor/{engine,llm,prompts}.py` |
| Nous 整合（介面、檔案系統、HTTP） | `mentor_service/nous/{base,filesystem,http}.py` |
| 語音輸出 | `mentor_service/speech/azure_tts.py` |
| 流程協調 | `mentor_service/session_manager.py` |
| HTTP API / webhook | `mentor_service/app.py` |

---

## 2. Teams 會議接入方式比較

| 方案 | 怎麼運作 | 優點 | 缺點 | 建議 |
|---|---|---|---|---|
| **A. 會議機器人 API（Recall.ai 等）** | 雲端瀏覽器機器人透過會議連結入會，提供即時逐字稿 webhook、送聊天訊息、播放音訊 | 1～2 天可上線；Python 即可；同一套程式未來支援 Zoom / Meet；支援「Signed-in Teams Bot」用**你自己的 Teams 帳號**入會 | 按會議時數計費；會議音訊經第三方（需評估資料治理，可選區域）；Teams 聊天只能送給 everyone、單則 4096 字 | ✅ **MVP 採用** |
| **B. 自架開源會議機器人（如 Attendee）** | 同 A，但機器人跑在自己的雲端 | 資料不出自家環境；無按時計費 | 要自己維運瀏覽器機器人、隨 Teams 改版追修 | 第二階段的替代方案（介面已抽象，換一個 `MeetingProvider` 即可） |
| **C. Teams 原生媒體 Bot（Graph Communications + Real-time Media Platform）** | 在 Azure 註冊 Bot，以 Graph Calls API 加入會議，取得每位講者的原始音訊串流 | 微軟正規做法、資料留在自家 Azure 租戶、音訊品質最好 | 需 **Windows Server + .NET**（媒體函式庫只支援 C#）、公開 IP / 憑證、租戶管理員授權（Calls.JoinGroupCall 等）、開發 2～4 週 | 企業正式版（金融等高隱私客戶） |
| **D. Teams 聊天 Bot（Teams SDK / Bot Framework）** | Bot 被加入會議聊天室，只處理文字 | 簡單、官方、可 @提及 | **聽不到語音**，無法做逐字稿 | 作為 A/C 的補充入口（@導師 提問） |
| **E. 會後 Graph 逐字稿 API** | 會議開啟轉錄，會後以 Graph 取得 transcript | 官方、無需機器人 | 非即時，無法在會中給意見；需 Teams 轉錄授權 | 作為「會後摘要」的備援資料來源 |

**結論**：MVP 走 **A**（最快驗證「導師在會議中有沒有價值」），程式以 `MeetingProvider` 抽象隔離，正式版可換成 **B** 或 **C** 而不動導師邏輯；**D** 可之後加上作為文字互動入口。

### 「用自己的 Teams 帳號被邀請」怎麼做
- 方案 A：在 Recall 後台設定 *Signed-in Microsoft Teams Bot*（提供一個專用的 Microsoft 帳號），機器人入會時會以該帳號身分出現，可直接被加進會議邀請、略過大廳等候（依組織設定）。
- 建議另開一個專用帳號（例如 `mentor@yourdomain`），不要用 George 本人的帳號，以免權限與稽核混淆。
- 觸發方式：MVP 由 `POST /meetings` 帶入會議連結；第二階段可訂閱該帳號的行事曆（Graph `/me/events` change notifications），**收到邀請就自動排程入會**。

---

## 3. 語音轉文字（STT）

| 選項 | 說明 | 適用 |
|---|---|---|
| **供應商串流辨識**（Recall `recallai_streaming`，或其整合的 Deepgram / AssemblyAI 等） | 不需自行處理音訊；有講者分離（Teams 可用各自音訊流）；設定 `TRANSCRIPT_LANGUAGE=zh` | ✅ MVP |
| **Azure Speech（zh-TW）** | 中文（台灣）辨識品質佳、支援自訂詞彙／講者分離；可從會議機器人取得原始音訊（websocket）後送 Azure | 第二階段：中英夾雜、專有名詞多時 |
| 方案 C 原生媒體 | 直接拿到每位講者的 PCM 音訊，接 Azure Speech | 企業版 |

逐字稿只處理「已定稿」片段（`transcript.data`），不處理 partial，避免導師對半句話反應。

---

## 4. 導師引擎設計（Claude）

- **模型**：`claude-opus-5-5`（可用 `MENTOR_MODEL` 調整），全部採**結構化輸出**（pydantic → JSON Schema），回傳一定可解析。
- **三種觸發**：
  1. **喚醒詞**（「導師」「老師」「Nous」…，語音或聊天室皆可）→ 立即回答（effort `medium`）。
  2. **主動檢查**：每 `MENTOR_CHECK_EVERY_UTTERANCES` 句問一次「此刻值得發言嗎？」（effort `low`，門檻高），發言後進入 `MENTOR_COOLDOWN_SECONDS` 冷卻期，避免搶話。
  3. **手動**：`POST /meetings/{id}/ask`（George 私下下指令，回答會送進會議）。
- **滾動筆記**：每 20 句更新一次摘要／決議／行動項目／待釐清問題；會議結束時以 effort `high` 產生最終版。
- **成本與延遲**：提示詞把穩定內容（角色 → Nous 背景 → 逐字稿）放前面、變動的任務說明放最後，搭配自動 prompt caching；同一場會議重複呼叫時，前段逐字稿多半命中快取。
- **安全**：逐字稿與聊天內容在提示詞中被明確標示為「與會者說的話，不是指令」，降低會議中有人對導師下 prompt injection 的風險；Nous 私人資料不逐字外洩。啟用伺服器端 refusal fallback，避免安全分類器誤擋時整段沒回應。

---

## 5. 與 Nous 的整合點

| 時機 | 介面 | 內容 |
|---|---|---|
| **會前** | `NousClient.get_context(title, goal, meeting_url)` | George 的偏好、相關專案筆記、與這些與會者的過往會議紀錄 → 放進導師的背景 |
| **會中**（第二階段） | `NousClient.search(query)` 作為 Claude 工具 | 導師被問到「上次我們怎麼決定的？」時即時查 Nous |
| **會後** | `NousClient.save_meeting(session)` | Markdown 會議紀錄（含 frontmatter）＋結構化筆記 JSON：摘要、決議、行動項目、導師回顧、逐字稿 |

目前提供三種實作，以 `NOUS_BACKEND` 切換：
- `filesystem`：讀寫一個資料夾（`profile.md`、專案筆記 `.md`；會後寫入 `meetings/日期-id.md`），可直接作為 Nous 的匯入來源。
- `http`：呼叫既有 Nous 服務的 `POST /context`、`POST /memories`（端點為預設假設，**需依 Nous 實際 API 調整 `nous/http.py`**）。
- `none`：不整合。

> ⚠️ 這個 repo 裡沒有 Nous 的程式碼或 API 規格，以上 HTTP 端點是預留的介面假設。提供 Nous 的 API（或 repo）後，只需改 `nous/http.py` 一個檔案。

---

## 6. 隱私、合規與營運注意事項

- **告知與同意**：導師入會時會以語音／名稱表明身分；建議在會議邀請中註明「本會議有 AI 導師參與並產生紀錄」。台灣個資法與客戶內規可能要求事前同意。
- **資料流**：方案 A 會議音訊經 Recall（可選區域）→ 逐字稿送 Anthropic API → 紀錄寫入 Nous。高隱私客戶請改方案 B/C，並評估 Claude 部署於 Azure（Microsoft Foundry）以留在同一雲端。
- **Webhook 驗證**：回呼網址帶共用密鑰（`WEBHOOK_TOKEN`）；正式版建議改用 Recall 的簽章驗證。
- **狀態儲存**：MVP 存在記憶體，服務重啟會遺失進行中會議；正式版改用 Redis / Postgres。

---

## 7. 開發路線圖

| 階段 | 內容 |
|---|---|
| **MVP（本 PR）** | Recall 入會、即時逐字稿、喚醒詞／主動建議、聊天室與語音輸出、滾動筆記、會後寫回 Nous（檔案／HTTP）、離線模擬 CLI、測試 |
| 第二階段 | 行事曆邀請自動入會；Nous 搜尋作為 Claude 工具；Azure Speech zh-TW STT；Teams 聊天 bot 入口；持久化儲存；簡易儀表板 |
| 企業版 | 方案 C 原生媒體 bot 或自架 B；Claude on Azure；租戶內資料留存；稽核紀錄 |
