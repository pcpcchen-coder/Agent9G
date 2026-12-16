"""導師引擎：決定何時說話、說什麼，以及維護滾動會議筆記。"""
from __future__ import annotations

import logging
import time

from ..models import MeetingNotes, MeetingSession, MentorDecision, MentorMessage, Utterance
from ..transcript import contains_wake_word, format_transcript, merge_consecutive
from .llm import LLM
from .prompts import ANSWER_TASK, DECIDE_TASK, MENTOR_SYSTEM, NOTES_TASK, build_context_block

log = logging.getLogger(__name__)


class MentorEngine:
    def __init__(
        self,
        llm: LLM,
        *,
        wake_words: list[str],
        proactive: bool = True,
        check_every_utterances: int = 8,
        cooldown_seconds: int = 180,
        notes_every_utterances: int = 20,
        clock=time.monotonic,
    ):
        self.llm = llm
        self.wake_words = wake_words
        self.proactive = proactive
        self.check_every = max(1, check_every_utterances)
        self.cooldown = cooldown_seconds
        self.notes_every = max(1, notes_every_utterances)
        self.clock = clock
        self._since_check: dict[str, int] = {}
        self._since_notes: dict[str, int] = {}
        self._last_spoke: dict[str, float] = {}

    # ---- prompt 組裝 ----
    def _prompt(self, session: MeetingSession, task: str) -> str:
        transcript = format_transcript(merge_consecutive(session.utterances)) or "（尚無內容）"
        ctx = build_context_block(title=session.title, goal=session.goal, nous_context=session.nous_context)
        # 穩定內容在前（背景 → 逐字稿），變動的任務說明在最後，利於快取
        return f"{ctx}\n\n<transcript>\n{transcript}\n</transcript>\n\n{task}"

    # ---- 主要入口：每收到一段逐字稿呼叫一次 ----
    async def on_utterance(self, session: MeetingSession, utt: Utterance) -> MentorMessage | None:
        sid = session.id
        self._since_check[sid] = self._since_check.get(sid, 0) + 1
        self._since_notes[sid] = self._since_notes.get(sid, 0) + 1

        if self._since_notes[sid] >= self.notes_every:
            self._since_notes[sid] = 0
            await self.refresh_notes(session)

        if contains_wake_word(utt.text, self.wake_words):
            self._since_check[sid] = 0
            return await self.answer(session, utt.speaker, utt.text)

        if not self.proactive or self._since_check[sid] < self.check_every:
            return None
        self._since_check[sid] = 0
        if self._in_cooldown(sid):
            return None
        return await self._decide(session)

    def _in_cooldown(self, sid: str) -> bool:
        last = self._last_spoke.get(sid)
        return last is not None and self.clock() - last < self.cooldown

    async def _decide(self, session: MeetingSession) -> MentorMessage | None:
        last = session.mentor_messages[-1].text if session.mentor_messages else "（尚未發言）"
        last_t = self._last_spoke.get(session.id)
        since = "∞" if last_t is None else str(int(self.clock() - last_t))
        decision = await self.llm.structured(
            system=MENTOR_SYSTEM,
            prompt=self._prompt(session, DECIDE_TASK.format(since_last=since, last_message=last)),
            schema=MentorDecision,
            effort="low",
        )
        log.info("mentor decision speak=%s reason=%s", decision.should_speak, decision.reason)
        if decision.should_speak and decision.message.strip():
            return self._record(session, decision.message, "proactive")
        return None

    async def answer(self, session: MeetingSession, speaker: str, question: str, trigger: str = "wake_word") -> MentorMessage:
        decision = await self.llm.structured(
            system=MENTOR_SYSTEM,
            prompt=self._prompt(session, ANSWER_TASK.format(speaker=speaker, question=question)),
            schema=MentorDecision,
            effort="medium",
        )
        text = decision.message.strip() or "我在聽，請再多說一點你想討論的方向。"
        return self._record(session, text, trigger)

    def _record(self, session: MeetingSession, text: str, trigger: str) -> MentorMessage:
        msg = MentorMessage(text=text, trigger=trigger)
        session.mentor_messages.append(msg)
        self._last_spoke[session.id] = self.clock()
        return msg

    async def refresh_notes(self, session: MeetingSession, *, final: bool = False) -> MeetingNotes:
        notes = await self.llm.structured(
            system=MENTOR_SYSTEM,
            prompt=self._prompt(session, NOTES_TASK.format(previous_notes=session.notes.model_dump_json())),
            schema=MeetingNotes,
            effort="high" if final else "low",
        )
        session.notes = notes
        return notes
