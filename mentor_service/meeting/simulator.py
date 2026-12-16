"""本機模擬供應商：不需真的進會議，方便開發、測試與展示。"""
from __future__ import annotations

import logging
import uuid

log = logging.getLogger(__name__)


class SimulatorProvider:
    name = "simulator"

    def __init__(self) -> None:
        self.chat_log: dict[str, list[str]] = {}
        self.audio_log: dict[str, list[bytes]] = {}

    async def join(self, *, session_id: str, meeting_url: str, bot_name: str, intro_mp3: bytes | None = None) -> str:
        bot_id = f"sim-{uuid.uuid4().hex[:8]}"
        self.chat_log[bot_id] = []
        self.audio_log[bot_id] = []
        log.info("[simulator] %s joined %s", bot_name, meeting_url)
        return bot_id

    async def leave(self, bot_id: str) -> None:
        log.info("[simulator] bot %s left", bot_id)

    async def send_chat(self, bot_id: str, text: str) -> None:
        self.chat_log.setdefault(bot_id, []).append(text)
        log.info("[simulator chat] %s", text)

    async def speak(self, bot_id: str, mp3: bytes) -> None:
        self.audio_log.setdefault(bot_id, []).append(mp3)
