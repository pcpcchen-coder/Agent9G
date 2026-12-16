from __future__ import annotations

import time
import uuid
from enum import Enum

from pydantic import BaseModel, Field


class Utterance(BaseModel):
    """一段已定稿的逐字稿（某位與會者說的一句/一段話）。"""

    speaker: str
    text: str
    start: float = 0.0  # 相對會議開始的秒數
    source: str = "speech"  # speech | chat


class MeetingStatus(str, Enum):
    joining = "joining"
    in_meeting = "in_meeting"
    ended = "ended"
    failed = "failed"


class ActionItem(BaseModel):
    owner: str = Field(description="負責人；不確定時填「未指定」")
    task: str
    due: str = Field(default="", description="期限；未提及時留空")


class MentorDecision(BaseModel):
    """導師在一次檢查中的判斷（結構化輸出）。"""

    should_speak: bool = Field(description="此刻是否值得發言介入")
    reason: str = Field(description="判斷理由（內部紀錄，不會送進會議）")
    message: str = Field(default="", description="若要發言，要送進會議的內容；繁體中文、精簡")


class MeetingNotes(BaseModel):
    """滾動整理的會議筆記，也是會後寫回 Nous 的內容。"""

    summary: str = ""
    key_points: list[str] = Field(default_factory=list)
    decisions: list[str] = Field(default_factory=list)
    action_items: list[ActionItem] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)
    mentor_reflections: list[str] = Field(
        default_factory=list, description="導師對這場會議的觀察與建議（會後回顧用）"
    )


class MentorMessage(BaseModel):
    text: str
    trigger: str  # wake_word | proactive | manual
    at: float = Field(default_factory=time.time)


class MeetingSession(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    meeting_url: str
    title: str = ""
    goal: str = ""
    provider_bot_id: str = ""
    status: MeetingStatus = MeetingStatus.joining
    utterances: list[Utterance] = Field(default_factory=list)
    notes: MeetingNotes = Field(default_factory=MeetingNotes)
    mentor_messages: list[MentorMessage] = Field(default_factory=list)
    nous_context: str = ""
    created_at: float = Field(default_factory=time.time)
