from __future__ import annotations

from .models import Utterance


def format_transcript(utterances: list[Utterance]) -> str:
    lines = []
    for u in utterances:
        mm, ss = divmod(int(u.start), 60)
        tag = "（聊天室）" if u.source == "chat" else ""
        lines.append(f"[{mm:02d}:{ss:02d}] {u.speaker}{tag}：{u.text}")
    return "\n".join(lines)


def merge_consecutive(utterances: list[Utterance]) -> list[Utterance]:
    """把同一位講者連續的短句合併，讓模型讀起來更像段落。"""
    merged: list[Utterance] = []
    for u in utterances:
        if merged and merged[-1].speaker == u.speaker and merged[-1].source == u.source:
            merged[-1] = merged[-1].model_copy(update={"text": merged[-1].text + " " + u.text})
        else:
            merged.append(u)
    return merged


def contains_wake_word(text: str, wake_words: list[str]) -> bool:
    lowered = text.lower()
    return any(w.lower() in lowered for w in wake_words)
