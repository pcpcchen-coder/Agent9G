# AI 導師會議服務（AI Mentor Meeting Service）

可被邀請進線上會議（MVP 以 **Microsoft Teams** 為主）的 AI 代理：在會議中**聆聽、整理重點、以導師身分提供意見**，會後把紀錄寫回 George 的 **Nous**。

- 架構與方案比較：[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)
- 會議接入：Recall.ai 會議機器人（可用自己的 Teams 帳號入會），介面已抽象，可換成自架或 Teams 原生媒體 bot
- 大腦：Claude（`claude-opus-5-5`，結構化輸出）
- 語音輸出（選用）：Azure Speech zh-TW 神經語音
- Nous 整合：會前取背景、會後寫回紀錄（檔案系統或 HTTP）

## 導師怎麼互動

| 觸發 | 說明 |
|---|---|
| 喚醒詞 | 有人在會議中說或在聊天室打「導師／老師／Nous …」→ 立即回答 |
| 主動建議 | 每 N 句檢查一次是否值得介入（離題、缺負責人或期限、風險被忽略…），門檻高且有冷卻時間 |
| 私下指令 | `POST /meetings/{id}/ask`，George 從會外下指令，回答送進會議 |
| 會議結束 | 產生最終筆記 → 聊天室送小結 → 離會 → 寫回 Nous |

## 快速開始

```bash
pip install -e ".[dev]"
cp .env.example .env      # 填入金鑰
ant auth login            # 或在 .env 設定 ANTHROPIC_API_KEY
```

### 1) 離線模擬（不用真的開會）

```bash
NOUS_DIR=examples/nous python -m mentor_service.cli examples/sample_meeting.txt \
  --title "AI 導師 MVP 規劃" --goal "決定 MVP 的技術路線"
```

會逐句播放範例逐字稿，印出導師何時發言、說什麼，最後輸出會議筆記並寫入 `examples/nous/meetings/`。

### 2) 真的進 Teams 會議

1. 申請 [Recall.ai](https://www.recall.ai/) API key；如要以自己的 Teams 帳號入會，在 Recall 後台設定 Signed-in Microsoft Teams Bot。
2. 讓本服務有公開網址（雲端主機，或開發時用 ngrok／cloudflared），填入 `PUBLIC_BASE_URL`。
3. `.env` 設定 `MEETING_PROVIDER=recall`、`RECALL_API_KEY`、`WEBHOOK_TOKEN`、`API_TOKEN`。
4. （選用）在 Recall 後台把狀態 webhook 指到 `{PUBLIC_BASE_URL}/webhooks/recall/status?token=...`，通話結束時會自動收尾。
5. 啟動並邀請導師：

```bash
python -m mentor_service          # 啟動在 :8000

curl -X POST localhost:8000/meetings -H "Authorization: Bearer $API_TOKEN" \
  -H "content-type: application/json" \
  -d '{"meeting_url":"https://teams.microsoft.com/l/meetup-join/...","title":"週會","goal":"確認 Q1 里程碑"}'

curl localhost:8000/meetings/<id> -H "Authorization: Bearer $API_TOKEN"            # 看即時筆記
curl -X POST localhost:8000/meetings/<id>/ask -H "Authorization: Bearer $API_TOKEN" \
  -H "content-type: application/json" -d '{"question":"幫我提醒大家行動項目要有期限"}'
curl -X POST localhost:8000/meetings/<id>/end -H "Authorization: Bearer $API_TOKEN"  # 結束並寫回 Nous
```

### 語音輸出

設定 `VOICE_OUTPUT=true` 與 `AZURE_SPEECH_KEY`：導師入會時會以語音自我介紹，之後的發言除了聊天室文字也會以 zh-TW 語音播放。

## 與 Nous 整合

| `NOUS_BACKEND` | 行為 |
|---|---|
| `filesystem` | 從 `NOUS_DIR` 讀 `profile.md` 與關鍵字相關的 `.md` 當背景；會後寫入 `NOUS_DIR/meetings/日期-id.md` |
| `http` | 呼叫 Nous 的 `POST /context` 與 `POST /memories`（預設介面，請依 Nous 實際 API 調整 `mentor_service/nous/http.py`） |
| `none` | 不整合 |

## 測試

```bash
pytest -q
```

## 專案結構

```
mentor_service/
  app.py               FastAPI：管理 API + Recall webhook
  session_manager.py   串接會議 → 導師 → 輸出 / Nous
  mentor/              導師引擎、Claude 呼叫、提示詞
  meeting/             會議接入（Recall、本機模擬）
  nous/                Nous 整合（檔案系統、HTTP）
  speech/              Azure TTS
  cli.py               離線模擬
docs/ARCHITECTURE.md   架構與方案比較
examples/              範例逐字稿與 Nous 資料
tests/
```
