"""FastAPI 服務。

管理端點（需 Bearer API_TOKEN）：
  POST /meetings                 邀請導師進會議 {meeting_url, title?, goal?}
  GET  /meetings/{id}            查看狀態、筆記、導師發言
  POST /meetings/{id}/ask        私下問導師（回答也會送進會議）
  POST /meetings/{id}/end        結束：產生最終筆記、送小結、離開、寫回 Nous
Recall 回呼：
  POST /webhooks/recall/realtime?token=...   即時逐字稿／聊天訊息
  POST /webhooks/recall/status?token=...     機器人狀態（通話結束時自動收尾）
"""
from __future__ import annotations

import hmac
import logging

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from pydantic import BaseModel

from .config import Settings, get_settings
from .meeting.recall import RecallProvider, parse_webhook
from .meeting.simulator import SimulatorProvider
from .mentor.engine import MentorEngine
from .mentor.llm import ClaudeLLM
from .models import MeetingSession
from .nous.base import NullNous
from .nous.filesystem import FilesystemNous
from .nous.http import HttpNous
from .session_manager import SessionManager
from .speech.azure_tts import AzureTTS

log = logging.getLogger(__name__)


class StartReq(BaseModel):
    meeting_url: str
    title: str = ""
    goal: str = ""


class AskReq(BaseModel):
    question: str
    speaker: str = "George"


def build_manager(settings: Settings) -> SessionManager:
    if settings.meeting_provider == "recall":
        provider = RecallProvider(
            api_key=settings.recall_api_key,
            region=settings.recall_region,
            webhook_url=f"{settings.public_base_url.rstrip('/')}/webhooks/recall/realtime?token={settings.webhook_token}",
            language=settings.transcript_language,
        )
    else:
        provider = SimulatorProvider()

    if settings.nous_backend == "http":
        nous = HttpNous(settings.nous_base_url, settings.nous_api_token)
    elif settings.nous_backend == "filesystem":
        nous = FilesystemNous(settings.nous_dir)
    else:
        nous = NullNous()

    tts = None
    if settings.voice_output and settings.azure_speech_key:
        tts = AzureTTS(key=settings.azure_speech_key, region=settings.azure_speech_region, voice=settings.azure_tts_voice)

    engine = MentorEngine(
        ClaudeLLM(settings.mentor_model),
        wake_words=settings.wake_words,
        proactive=settings.mentor_proactive,
        check_every_utterances=settings.mentor_check_every_utterances,
        cooldown_seconds=settings.mentor_cooldown_seconds,
    )
    return SessionManager(provider=provider, engine=engine, nous=nous, bot_name=settings.bot_name, tts=tts)


def create_app(manager: SessionManager | None = None, settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    manager = manager or build_manager(settings)
    app = FastAPI(title="AI 導師會議服務", version="0.1.0")
    app.state.manager = manager

    def require_api_token(authorization: str = Header(default="")) -> None:
        if settings.api_token and not hmac.compare_digest(authorization, f"Bearer {settings.api_token}"):
            raise HTTPException(401, "invalid api token")

    def require_webhook_token(token: str = Query(default="")) -> None:
        if settings.webhook_token and not hmac.compare_digest(token, settings.webhook_token):
            raise HTTPException(401, "invalid webhook token")

    def get_session(session_id: str) -> MeetingSession:
        s = manager.sessions.get(session_id)
        if not s:
            raise HTTPException(404, "meeting not found")
        return s

    @app.get("/healthz")
    async def healthz():
        return {"ok": True, "provider": manager.provider.name}

    @app.post("/meetings", dependencies=[Depends(require_api_token)])
    async def start_meeting(req: StartReq):
        s = await manager.start(meeting_url=req.meeting_url, title=req.title, goal=req.goal)
        return {"id": s.id, "status": s.status, "bot_id": s.provider_bot_id}

    @app.get("/meetings/{session_id}", dependencies=[Depends(require_api_token)])
    async def get_meeting(session_id: str):
        s = get_session(session_id)
        return s.model_dump(exclude={"nous_context"})

    @app.post("/meetings/{session_id}/ask", dependencies=[Depends(require_api_token)])
    async def ask(session_id: str, req: AskReq):
        get_session(session_id)
        msg = await manager.ask(session_id, req.question, req.speaker)
        return msg.model_dump()

    @app.post("/meetings/{session_id}/end", dependencies=[Depends(require_api_token)])
    async def end(session_id: str):
        get_session(session_id)
        saved = await manager.end(session_id)
        return {"saved_to": saved, "notes": manager.sessions[session_id].notes.model_dump()}

    @app.post("/webhooks/recall/realtime", dependencies=[Depends(require_webhook_token)])
    async def recall_realtime(body: dict):
        event, bot_id, utt = parse_webhook(body)
        session = manager.session_for_bot(bot_id)
        if session and utt:
            manager.ingest(session, utt)
        return {"ok": True}

    @app.post("/webhooks/recall/status", dependencies=[Depends(require_webhook_token)])
    async def recall_status(body: dict):
        event = body.get("event", "")
        bot_id = ((body.get("data") or {}).get("bot") or {}).get("id", "")
        session = manager.session_for_bot(bot_id)
        if session and event in ("bot.call_ended", "bot.done", "bot.fatal"):
            await manager.end(session.id)
        return {"ok": True}

    return app


def main() -> None:  # pragma: no cover
    import uvicorn

    logging.basicConfig(level=logging.INFO)
    uvicorn.run(create_app(), host="0.0.0.0", port=8000)
