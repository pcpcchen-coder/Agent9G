from fastapi.testclient import TestClient

from mentor_service.app import create_app
from mentor_service.config import Settings
from mentor_service.meeting.simulator import SimulatorProvider
from mentor_service.mentor.engine import MentorEngine
from mentor_service.mentor.llm import FakeLLM
from mentor_service.models import MeetingNotes, MentorDecision
from mentor_service.nous.filesystem import FilesystemNous
from mentor_service.session_manager import SessionManager


def build(tmp_path):
    (tmp_path / "profile.md").write_text("George 偏好結論先行", encoding="utf-8")
    llm = FakeLLM({
        MentorDecision: [MentorDecision(should_speak=True, reason="asked", message="建議先用 Recall 驗證")],
        MeetingNotes: [MeetingNotes(summary="討論 MVP 路線", decisions=["先做 Teams"])],
    })
    provider = SimulatorProvider()
    engine = MentorEngine(llm, wake_words=["導師"], check_every_utterances=99)
    mgr = SessionManager(provider=provider, engine=engine, nous=FilesystemNous(tmp_path), bot_name="AI 導師")
    settings = Settings(api_token="secret", webhook_token="wh", _env_file=None)
    return TestClient(create_app(mgr, settings)), mgr, provider, llm


def test_full_flow(tmp_path):
    client, mgr, provider, llm = build(tmp_path)
    auth = {"Authorization": "Bearer secret"}
    assert client.post("/meetings", json={"meeting_url": "u"}).status_code == 401

    r = client.post("/meetings", json={"meeting_url": "https://teams/x", "title": "MVP", "goal": "選路線"}, headers=auth)
    sid, bot = r.json()["id"], r.json()["bot_id"]
    assert mgr.sessions[sid].nous_context.startswith("## profile.md")

    hook = {"event": "transcript.data", "data": {"data": {"words": [{"text": "導師", "start_timestamp": {"relative": 3}}, {"text": "你怎麼看"}], "participant": {"id": 1, "name": "George"}}, "bot": {"id": bot}}}
    assert client.post("/webhooks/recall/realtime?token=bad", json=hook).status_code == 401
    assert client.post("/webhooks/recall/realtime?token=wh", json=hook).status_code == 200

    # 背景任務在 TestClient 的事件迴圈中完成
    import time
    for _ in range(50):
        if provider.chat_log[bot]:
            break
        time.sleep(0.02)
    assert provider.chat_log[bot][0] == "🧭 建議先用 Recall 驗證"

    r = client.post(f"/meetings/{sid}/end", headers=auth)
    saved = r.json()["saved_to"]
    assert saved.endswith(".md")
    md = open(saved, encoding="utf-8").read()
    assert "討論 MVP 路線" in md and "George：導師你怎麼看" in md
    assert "會議小結" in provider.chat_log[bot][-1]
    detail = client.get(f"/meetings/{sid}", headers=auth).json()
    assert detail["status"] == "ended" and "nous_context" not in detail
