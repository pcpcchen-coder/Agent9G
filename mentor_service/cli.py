"""離線模擬：讀一份逐字稿檔，逐句餵給導師，看他何時發言、最後產生什麼筆記。

逐字稿格式（每行一句）：  講者：內容
用法：
  python -m mentor_service.cli examples/sample_meeting.txt --title "Q1 產品規劃" --goal "決定 MVP 範圍"
"""
from __future__ import annotations

import argparse
import asyncio
import logging

from .config import get_settings
from .mentor.engine import MentorEngine
from .mentor.llm import ClaudeLLM
from .meeting.simulator import SimulatorProvider
from .models import Utterance
from .nous.filesystem import FilesystemNous
from .session_manager import SessionManager


def parse_lines(text: str) -> list[Utterance]:
    out = []
    for i, line in enumerate(l.strip() for l in text.splitlines()):
        if not line or line.startswith("#"):
            continue
        sep = "：" if "：" in line else ":"
        speaker, _, content = line.partition(sep)
        if content:
            out.append(Utterance(speaker=speaker.strip(), text=content.strip(), start=i * 15.0))
    return out


async def run(path: str, title: str, goal: str) -> None:
    settings = get_settings()
    engine = MentorEngine(
        ClaudeLLM(settings.mentor_model),
        wake_words=settings.wake_words,
        check_every_utterances=settings.mentor_check_every_utterances,
        cooldown_seconds=0,
    )
    manager = SessionManager(
        provider=SimulatorProvider(), engine=engine, nous=FilesystemNous(settings.nous_dir), bot_name=settings.bot_name
    )
    session = await manager.start(meeting_url="simulated://meeting", title=title, goal=goal)
    with open(path, encoding="utf-8") as f:
        utterances = parse_lines(f.read())
    for u in utterances:
        print(f"{u.speaker}：{u.text}")
        msg = await manager.process(session, u)
        if msg:
            print(f"\n  🧭 [導師/{msg.trigger}] {msg.text}\n")
    saved = await manager.end(session.id)
    print("\n===== 會議筆記 =====")
    print(session.notes.model_dump_json(indent=2))
    print(f"\n已寫回 Nous：{saved}")


def main() -> None:
    logging.basicConfig(level=logging.WARNING)
    p = argparse.ArgumentParser(description="AI 導師會議模擬")
    p.add_argument("transcript")
    p.add_argument("--title", default="")
    p.add_argument("--goal", default="")
    a = p.parse_args()
    asyncio.run(run(a.transcript, a.title, a.goal))


if __name__ == "__main__":
    main()
