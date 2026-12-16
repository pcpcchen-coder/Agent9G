"""串起「會議接入 → 逐字稿 → 導師引擎 → 回到會議／Nous」的協調器。"""
from __future__ import annotations

import asyncio
import logging

from .meeting.base import MeetingProvider
from .mentor.engine import MentorEngine
from .models import MeetingSession, MeetingStatus, MentorMessage, Utterance
from .nous.base import NousClient
from .speech.azure_tts import AzureTTS

log = logging.getLogger(__name__)

INTRO_TEXT = "大家好，我是 AI 導師，會在旁聆聽並整理重點。需要我時，直接叫「導師」就可以。"


class SessionManager:
    def __init__(
        self,
        *,
        provider: MeetingProvider,
        engine: MentorEngine,
        nous: NousClient,
        bot_name: str,
        tts: AzureTTS | None = None,
    ):
        self.provider = provider
        self.engine = engine
        self.nous = nous
        self.bot_name = bot_name
        self.tts = tts
        self.sessions: dict[str, MeetingSession] = {}
        self._by_bot: dict[str, str] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._tasks: set[asyncio.Task] = set()

    # ---- 生命週期 ----
    async def start(self, *, meeting_url: str, title: str = "", goal: str = "") -> MeetingSession:
        session = MeetingSession(meeting_url=meeting_url, title=title, goal=goal)
        self.sessions[session.id] = session
        self._locks[session.id] = asyncio.Lock()
        try:
            session.nous_context = await self.nous.get_context(title=title, goal=goal, meeting_url=meeting_url)
        except Exception:  # Nous 掛掉不該讓導師無法入會
            log.exception("Nous get_context failed; continuing without context")
        intro = None
        if self.tts:
            try:
                intro = await self.tts.synthesize(INTRO_TEXT)
            except Exception:
                log.exception("TTS intro failed; joining without voice")
        try:
            bot_id = await self.provider.join(
                session_id=session.id, meeting_url=meeting_url, bot_name=self.bot_name, intro_mp3=intro
            )
        except Exception:
            session.status = MeetingStatus.failed
            raise
        session.provider_bot_id = bot_id
        session.status = MeetingStatus.in_meeting
        self._by_bot[bot_id] = session.id
        return session

    async def end(self, session_id: str) -> str:
        session = self.sessions[session_id]
        if session.status == MeetingStatus.ended:
            return ""
        session.status = MeetingStatus.ended
        async with self._locks[session_id]:
            if session.utterances:
                await self.engine.refresh_notes(session, final=True)
        if session.notes.summary:
            await self._safe(self.provider.send_chat(session.provider_bot_id, _chat_summary(session)))
        await self._safe(self.provider.leave(session.provider_bot_id))
        try:
            return await self.nous.save_meeting(session)
        except Exception:
            log.exception("Nous save_meeting failed")
            return ""

    # ---- 輸入 ----
    def session_for_bot(self, bot_id: str) -> MeetingSession | None:
        sid = self._by_bot.get(bot_id)
        return self.sessions.get(sid) if sid else None

    def ingest(self, session: MeetingSession, utt: Utterance) -> None:
        """webhook 用：立即記下逐字稿，導師的思考丟到背景，讓 webhook 能快速回應。"""
        session.utterances.append(utt)
        task = asyncio.create_task(self._think(session, utt))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def process(self, session: MeetingSession, utt: Utterance) -> MentorMessage | None:
        """同步版本（CLI／測試用）。"""
        session.utterances.append(utt)
        return await self._think(session, utt)

    async def ask(self, session_id: str, question: str, speaker: str = "George") -> MentorMessage:
        session = self.sessions[session_id]
        async with self._locks[session_id]:
            msg = await self.engine.answer(session, speaker, question, trigger="manual")
        await self._deliver(session, msg)
        return msg

    async def drain(self) -> None:
        if self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)

    # ---- 內部 ----
    async def _think(self, session: MeetingSession, utt: Utterance) -> MentorMessage | None:
        if session.status != MeetingStatus.in_meeting:
            return None
        lock = self._locks[session.id]
        try:
            async with lock:
                msg = await self.engine.on_utterance(session, utt)
        except Exception:
            log.exception("mentor engine failed")
            return None
        if msg:
            await self._deliver(session, msg)
        return msg

    async def _deliver(self, session: MeetingSession, msg: MentorMessage) -> None:
        await self._safe(self.provider.send_chat(session.provider_bot_id, f"🧭 {msg.text}"))
        if self.tts:
            try:
                audio = await self.tts.synthesize(msg.text)
                await self.provider.speak(session.provider_bot_id, audio)
            except Exception:
                log.exception("voice output failed")

    @staticmethod
    async def _safe(coro) -> None:
        try:
            await coro
        except Exception:
            log.exception("provider call failed")


def _chat_summary(s: MeetingSession) -> str:
    lines = ["🧭 會議小結", s.notes.summary]
    if s.notes.action_items:
        lines.append("行動項目：")
        lines += [f"• {a.task}（{a.owner}{'，' + a.due if a.due else ''}）" for a in s.notes.action_items]
    return "\n".join(lines)
