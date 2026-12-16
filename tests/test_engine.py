import pytest

from mentor_service.mentor.engine import MentorEngine
from mentor_service.mentor.llm import FakeLLM, strict_json_schema
from mentor_service.models import MeetingNotes, MeetingSession, MentorDecision, Utterance


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def make(llm, **kw):
    clock = Clock()
    defaults = dict(wake_words=["導師"], check_every_utterances=3, cooldown_seconds=60, notes_every_utterances=100, clock=clock)
    defaults.update(kw)
    return MentorEngine(llm, **defaults), clock


async def test_wake_word_triggers_answer():
    llm = FakeLLM({MentorDecision: [MentorDecision(should_speak=True, reason="asked", message="先做 Recall 原型")]})
    engine, _ = make(llm)
    s = MeetingSession(meeting_url="x")
    u = Utterance(speaker="George", text="導師，你覺得呢？")
    s.utterances.append(u)
    msg = await engine.on_utterance(s, u)
    assert msg and msg.trigger == "wake_word" and msg.text == "先做 Recall 原型"
    assert "George" in llm.calls[0]["prompt"] and "導師，你覺得呢？" in llm.calls[0]["prompt"]


async def test_proactive_check_runs_every_n_and_respects_cooldown():
    llm = FakeLLM({MentorDecision: [MentorDecision(should_speak=True, reason="r", message="提醒：行動項目缺期限")]})
    engine, clock = make(llm)
    s = MeetingSession(meeting_url="x")
    results = []
    for i in range(6):
        u = Utterance(speaker="A", text=f"句子{i}")
        s.utterances.append(u)
        results.append(await engine.on_utterance(s, u))
    # 第 3 句觸發並發言；第 6 句時仍在冷卻期 → 不呼叫模型
    assert results[2] is not None and results[5] is None
    assert len(llm.calls) == 1
    clock.t += 61
    for i in range(3):
        u = Utterance(speaker="A", text=f"後續{i}")
        s.utterances.append(u)
        last = await engine.on_utterance(s, u)
    assert last is not None and len(llm.calls) == 2


async def test_silent_decision_returns_none():
    llm = FakeLLM({MentorDecision: [MentorDecision(should_speak=False, reason="討論順利")]})
    engine, _ = make(llm, check_every_utterances=1)
    s = MeetingSession(meeting_url="x")
    u = Utterance(speaker="A", text="嗯")
    assert await engine.on_utterance(s, u) is None
    assert s.mentor_messages == []


async def test_refresh_notes_updates_session():
    notes = MeetingNotes(summary="決定先做 Teams", decisions=["MVP 先支援 Teams"])
    llm = FakeLLM({MeetingNotes: [notes]})
    engine, _ = make(llm)
    s = MeetingSession(meeting_url="x")
    await engine.refresh_notes(s, final=True)
    assert s.notes.summary == "決定先做 Teams" and llm.calls[0]["effort"] == "high"


def test_strict_schema_is_closed_and_inlined():
    schema = strict_json_schema(MeetingNotes)
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == set(schema["properties"])
    item = schema["properties"]["action_items"]["items"]
    assert item["additionalProperties"] is False and "$ref" not in str(schema)
