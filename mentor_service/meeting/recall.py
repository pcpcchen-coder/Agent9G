"""Recall.ai 會議機器人供應商。

機器人以一般與會者身分透過會議連結加入 Teams／Zoom／Google Meet，
Recall 將即時逐字稿（transcript.data）與聊天訊息以 webhook 推送回本服務。
若在 Recall 後台設定「Signed-in Microsoft Teams Bot」，機器人會以你自己的 Teams 帳號登入入會。
文件：https://docs.recall.ai/docs/bot-real-time-transcription
"""
from __future__ import annotations

import base64
import re
import logging
from typing import Any

import httpx

from ..models import Utterance

log = logging.getLogger(__name__)

TEAMS_CHAT_LIMIT = 4096


class RecallProvider:
    name = "recall"

    def __init__(
        self,
        *,
        api_key: str,
        region: str,
        webhook_url: str,
        language: str = "zh",
        client: httpx.AsyncClient | None = None,
    ):
        self.base = f"https://{region}.recall.ai/api/v1"
        self.webhook_url = webhook_url
        self.language = language
        self.client = client or httpx.AsyncClient(timeout=30)
        self.headers = {"Authorization": api_key, "accept": "application/json"}

    def build_create_payload(
        self, *, session_id: str, meeting_url: str, bot_name: str, intro_mp3: bytes | None = None
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "meeting_url": meeting_url,
            "bot_name": bot_name,
            "metadata": {"session_id": session_id},
            "recording_config": {
                "transcript": {
                    "provider": {
                        "recallai_streaming": {
                            "mode": "prioritize_low_latency",
                            "language_code": self.language,
                        }
                    },
                    "diarization": {"use_separate_streams_when_available": True},
                },
                "realtime_endpoints": [
                    {
                        "type": "webhook",
                        "url": self.webhook_url,
                        "events": ["transcript.data", "participant_events.chat_message"],
                    }
                ],
            },
        }
        if intro_mp3:
            # 開啟自動音訊輸出（入會時播放自我介紹），之後才能呼叫 output_audio 讓導師說話
            payload["automatic_audio_output"] = {
                "in_call_recording": {"data": {"kind": "mp3", "b64_data": base64.b64encode(intro_mp3).decode()}}
            }
        return payload

    async def join(self, *, session_id: str, meeting_url: str, bot_name: str, intro_mp3: bytes | None = None) -> str:
        payload = self.build_create_payload(
            session_id=session_id, meeting_url=meeting_url, bot_name=bot_name, intro_mp3=intro_mp3
        )
        r = await self.client.post(f"{self.base}/bot/", headers=self.headers, json=payload)
        r.raise_for_status()
        return r.json()["id"]

    async def leave(self, bot_id: str) -> None:
        r = await self.client.post(f"{self.base}/bot/{bot_id}/leave_call/", headers=self.headers)
        r.raise_for_status()

    async def send_chat(self, bot_id: str, text: str) -> None:
        # Teams 只支援送給 everyone，且單則上限 4096 字
        for chunk in _chunks(text, TEAMS_CHAT_LIMIT):
            r = await self.client.post(
                f"{self.base}/bot/{bot_id}/send_chat_message/",
                headers=self.headers,
                json={"to": "everyone", "message": chunk},
            )
            r.raise_for_status()

    async def speak(self, bot_id: str, mp3: bytes) -> None:
        r = await self.client.post(
            f"{self.base}/bot/{bot_id}/output_audio/",
            headers=self.headers,
            json={"kind": "mp3", "b64_data": base64.b64encode(mp3).decode()},
        )
        r.raise_for_status()


def parse_webhook(body: dict[str, Any]) -> tuple[str, str, Utterance | None]:
    """把 Recall 的即時事件轉成 (event, bot_id, Utterance)。不認得的事件回傳 utterance=None。"""
    event = body.get("event", "")
    data = body.get("data") or {}
    bot_id = (data.get("bot") or {}).get("id", "")
    inner = data.get("data") or {}
    participant = inner.get("participant") or {}
    speaker = participant.get("name") or f"與會者{participant.get('id', '?')}"

    if event == "transcript.data":
        words = inner.get("words") or []
        text = " ".join(w.get("text", "") for w in words).strip()
        # 中文辨識結果常已含完整句子，以空白串接後去掉中日韓字元間多餘的空白
        text = _tidy_cjk(text)
        start = ((words[0].get("start_timestamp") or {}).get("relative") or 0.0) if words else 0.0
        if text:
            return event, bot_id, Utterance(speaker=speaker, text=text, start=float(start), source="speech")
    elif event == "participant_events.chat_message":
        text = ((inner.get("data") or {}).get("text") or "").strip()
        ts = (inner.get("timestamp") or {}).get("relative") or 0.0
        if text:
            return event, bot_id, Utterance(speaker=speaker, text=text, start=float(ts), source="chat")
    return event, bot_id, None


def _tidy_cjk(text: str) -> str:


    return re.sub(r"(?<=[　-鿿＀-￯]) (?=[　-鿿＀-￯])", "", text)


def _chunks(text: str, size: int) -> list[str]:
    return [text[i : i + size] for i in range(0, len(text), size)] or [""]

