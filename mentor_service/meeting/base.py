"""會議接入層抽象：任何能「加入會議、收逐字稿、在會議中發言」的方式都實作這個介面。"""
from __future__ import annotations

from typing import Protocol


class MeetingProvider(Protocol):
    name: str

    async def join(
        self, *, session_id: str, meeting_url: str, bot_name: str, intro_mp3: bytes | None = None
    ) -> str:
        """讓機器人加入會議，回傳供應商端的 bot id。intro_mp3 為入會時播放的自我介紹（選用）。"""

    async def leave(self, bot_id: str) -> None: ...

    async def send_chat(self, bot_id: str, text: str) -> None:
        """在會議聊天室送出文字。"""

    async def speak(self, bot_id: str, mp3: bytes) -> None:
        """在會議中播放語音（mp3）。不支援時可直接略過。"""
