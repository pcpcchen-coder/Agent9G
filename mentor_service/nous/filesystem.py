"""以本機資料夾模擬 Nous：
- profile.md / *.md：背景知識，會依會議名稱與目標的關鍵字挑選
- meetings/<日期>-<id>.md：會後寫回的會議紀錄（Markdown，方便再匯入 Nous）
"""
from __future__ import annotations

import re
import time
from pathlib import Path

from ..models import MeetingSession
from ..transcript import format_transcript

MAX_CONTEXT_CHARS = 20_000


class FilesystemNous:
    def __init__(self, root: str | Path):
        self.root = Path(root)

    async def get_context(self, *, title: str, goal: str, meeting_url: str) -> str:
        if not self.root.exists():
            return ""
        keywords = {k for k in re.split(r"[\s,，、。:：/]+", f"{title} {goal}") if len(k) >= 2}
        picked: list[str] = []
        profile = self.root / "profile.md"
        if profile.exists():
            picked.append(f"## profile.md\n{profile.read_text(encoding='utf-8')}")
        scored = []
        for p in sorted(self.root.rglob("*.md")):
            if p == profile:
                continue
            text = p.read_text(encoding="utf-8")
            score = sum(text.count(k) for k in keywords)
            if score:
                scored.append((score, p, text))
        for _, p, text in sorted(scored, key=lambda x: -x[0])[:5]:
            picked.append(f"## {p.relative_to(self.root)}\n{text}")
        return "\n\n".join(picked)[:MAX_CONTEXT_CHARS]

    async def save_meeting(self, session: MeetingSession) -> str:
        out = self.root / "meetings"
        out.mkdir(parents=True, exist_ok=True)
        day = time.strftime("%Y-%m-%d", time.localtime(session.created_at))
        path = out / f"{day}-{session.id}.md"
        path.write_text(render_markdown(session), encoding="utf-8")
        return str(path)


def render_markdown(s: MeetingSession) -> str:
    n = s.notes
    day = time.strftime("%Y-%m-%d %H:%M", time.localtime(s.created_at))

    def bullets(items: list[str]) -> str:
        return "\n".join(f"- {i}" for i in items) or "- （無）"

    actions = "\n".join(
        f"- [ ] {a.task}（負責：{a.owner}{'，期限：' + a.due if a.due else ''}）" for a in n.action_items
    ) or "- （無）"
    mentor = "\n".join(f"- [{m.trigger}] {m.text}" for m in s.mentor_messages) or "- （無）"
    return f"""---
type: meeting
source: ai-mentor
meeting_id: {s.id}
title: {s.title or '未命名會議'}
date: {day}
url: {s.meeting_url}
---

# {s.title or '未命名會議'}

**目標**：{s.goal or '（未提供）'}

## 摘要
{n.summary or '（無）'}

## 重點
{bullets(n.key_points)}

## 決議
{bullets(n.decisions)}

## 行動項目
{actions}

## 待釐清問題
{bullets(n.open_questions)}

## 導師回顧（給 George）
{bullets(n.mentor_reflections)}

## 導師在會議中的發言
{mentor}

## 逐字稿
```
{format_transcript(s.utterances)}
```
"""
