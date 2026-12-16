"""Azure Speech 文字轉語音（zh-TW 神經語音），讓導師可以「開口說話」。"""
from __future__ import annotations

from xml.sax.saxutils import escape

import httpx


class AzureTTS:
    def __init__(self, *, key: str, region: str, voice: str = "zh-TW-HsiaoChenNeural", client: httpx.AsyncClient | None = None):
        self.url = f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1"
        self.key = key
        self.voice = voice
        self.client = client or httpx.AsyncClient(timeout=30)

    def ssml(self, text: str) -> str:
        lang = "-".join(self.voice.split("-")[:2])
        return f'<speak version="1.0" xml:lang="{lang}"><voice name="{self.voice}">{escape(text)}</voice></speak>'

    async def synthesize(self, text: str) -> bytes:
        r = await self.client.post(
            self.url,
            headers={
                "Ocp-Apim-Subscription-Key": self.key,
                "Content-Type": "application/ssml+xml",
                "X-Microsoft-OutputFormat": "audio-24khz-48kbitrate-mono-mp3",
                "User-Agent": "ai-mentor-meeting",
            },
            content=self.ssml(text).encode("utf-8"),
        )
        r.raise_for_status()
        return r.content
