"""Nous 整合點。

會前：get_context() 取得與這場會議相關的背景（George 的個人資料、專案、過往會議紀錄…）
會後：save_meeting() 把逐字稿、筆記、導師建議寫回 Nous，成為新的知識。
"""
from __future__ import annotations

from typing import Protocol

from ..models import MeetingSession


class NousClient(Protocol):
    async def get_context(self, *, title: str, goal: str, meeting_url: str) -> str: ...

    async def save_meeting(self, session: MeetingSession) -> str:
        """回傳寫入後的位置／id。"""


class NullNous:
    async def get_context(self, *, title: str, goal: str, meeting_url: str) -> str:
        return ""

    async def save_meeting(self, session: MeetingSession) -> str:
        return ""
