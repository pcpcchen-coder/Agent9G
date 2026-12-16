import httpx

from mentor_service.meeting.recall import RecallProvider, parse_webhook


def transcript_event(words, name="Amy", bot="bot-1"):
    return {
        "event": "transcript.data",
        "data": {
            "data": {
                "words": [{"text": w, "start_timestamp": {"relative": 12.5}, "end_timestamp": None} for w in words],
                "participant": {"id": 7, "name": name},
            },
            "bot": {"id": bot, "metadata": {}},
        },
    }


def test_parse_transcript_event_joins_cjk():
    event, bot, utt = parse_webhook(transcript_event(["我們", "先做", "Teams", "版本"]))
    assert event == "transcript.data" and bot == "bot-1"
    assert utt.speaker == "Amy" and utt.text == "我們先做 Teams 版本" and utt.start == 12.5


def test_parse_chat_event():
    body = {
        "event": "participant_events.chat_message",
        "data": {"data": {"participant": {"id": 1, "name": "George"}, "data": {"text": "@導師 幫我總結"}, "timestamp": {"relative": 30}}, "bot": {"id": "b"}},
    }
    _, _, utt = parse_webhook(body)
    assert utt.source == "chat" and utt.text == "@導師 幫我總結"


def test_unknown_event_ignored():
    assert parse_webhook({"event": "bot.status_change", "data": {}})[2] is None


async def test_join_and_chat_requests():
    seen = []

    def handler(request: httpx.Request):
        seen.append(request)
        if request.url.path.endswith("/bot/"):
            return httpx.Response(201, json={"id": "bot-xyz"})
        return httpx.Response(200, json={})

    p = RecallProvider(
        api_key="k", region="us-west-2", webhook_url="https://h/webhooks?token=t",
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    bot = await p.join(session_id="s1", meeting_url="https://teams.microsoft.com/l/meetup-join/abc", bot_name="AI 導師")
    assert bot == "bot-xyz"
    import json
    body = json.loads(seen[0].content)
    assert body["recording_config"]["realtime_endpoints"][0]["url"] == "https://h/webhooks?token=t"
    assert "automatic_audio_output" not in body
    await p.send_chat(bot, "x" * 5000)  # Teams 上限 4096 → 分兩則
    chats = [r for r in seen if r.url.path.endswith("send_chat_message/")]
    assert len(chats) == 2 and json.loads(chats[0].content)["to"] == "everyone"
    assert seen[0].headers["Authorization"] == "k"
