"""透過 HTTP 與既有 Nous 服務整合。

預期 Nous 提供兩個端點（若實際 API 不同，只需改這個檔案）：
  POST {base}/context   body: {"query": str, "title": str, "goal": str}  -> {"context": str}
  POST {base}/memories  body: {"type": "meeting", "title", "markdown", "notes", "meeting_id"} -> {"id": str}
"""
from __future__ import annotations

import httpx

from ..models import MeetingSession
from .filesystem import render_markdown


class HttpNous:
    def __init__(self, base_url: str, token: str = "", client: httpx.AsyncClient | None = None):
        self.base = base_url.rstrip("/")
        self.client = client or httpx.AsyncClient(timeout=30)
        self.headers = {"Authorization": f"Bearer {token}"} if token else {}

    async def get_context(self, *, title: str, goal: str, meeting_url: str) -> str:
        r = await self.client.post(
            f"{self.base}/context",
            headers=self.headers,
            json={"query": f"{title} {goal}".strip(), "title": title, "goal": goal},
        )
        r.raise_for_status()
        return r.json().get("context", "")

    async def save_meeting(self, session: MeetingSession) -> str:
        r = await self.client.post(
            f"{self.base}/memories",
            headers=self.headers,
            json={
                "type": "meeting",
                "meeting_id": session.id,
                "title": session.title,
                "markdown": render_markdown(session),
                "notes": session.notes.model_dump(),
            },
        )
        r.raise_for_status()
        return str(r.json().get("id", ""))
