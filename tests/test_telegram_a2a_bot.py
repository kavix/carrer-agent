"""Tests for Telegram A2A client bot and context bridge."""

import asyncio
from typing import Any, AsyncIterator

import httpx
from a2a import types

from carrer_agent.telegram_bot import (
    WELCOME_TEXT,
    A2AChatBridge,
    TelegramBotRunner,
    clean_a2a_chunks,
    extract_text_from_stream_response,
)


class _FakeA2AClient:
    """Minimal mock of a2a.client.Client yielding StreamResponse events."""

    def __init__(self) -> None:
        self.requests: list[types.SendMessageRequest] = []

    async def send_message(
        self, request: types.SendMessageRequest, **_: Any
    ) -> AsyncIterator[types.StreamResponse]:
        self.requests.append(request)
        yield types.StreamResponse(
            message=types.Message(
                message_id="m1",
                context_id="ctx-123",
                role=types.Role.ROLE_AGENT,
                parts=[types.Part(text="Agency verified: ASIALINK (Licence 0670).")],
            )
        )


def test_extract_text_from_stream_response_handles_message_and_artifact() -> None:
    """StreamResponse extractor reads both Message and ArtifactUpdate payloads."""
    msg_event = types.StreamResponse(
        message=types.Message(
            message_id="m1",
            context_id="c1",
            role=types.Role.ROLE_AGENT,
            parts=[types.Part(text="Hello")],
        )
    )
    ctx, chunks = extract_text_from_stream_response(msg_event)
    assert ctx == "c1"
    assert chunks == ["Hello"]

    art_event = types.StreamResponse(
        artifact_update=types.TaskArtifactUpdateEvent(
            task_id="t1",
            context_id="c2",
            artifact=types.Artifact(
                artifact_id="a1",
                parts=[types.Part(text="Risk Report: Medium Risk")],
            ),
        )
    )
    ctx2, chunks2 = extract_text_from_stream_response(art_event)
    assert ctx2 == "c2"
    assert chunks2 == ["Risk Report: Medium Risk"]


def test_a2a_chat_bridge_tracks_and_resets_context() -> None:
    """A2AChatBridge persists context_id per chat_id and clears on reset."""
    fake = _FakeA2AClient()
    bridge = A2AChatBridge(a2a_url="http://localhost:8002", client=fake)  # type: ignore[arg-type]

    reply1 = asyncio.run(bridge.send(42, "Check Asialink"))
    assert "ASIALINK" in reply1
    assert fake.requests[0].message.context_id == ""

    asyncio.run(bridge.send(42, "What is the max fee?"))
    assert fake.requests[1].message.context_id == "ctx-123"

    bridge.reset_chat(42)
    asyncio.run(bridge.send(42, "New check"))
    assert fake.requests[2].message.context_id == ""


def test_a2a_chat_bridge_normalizes_missing_scheme() -> None:
    """Bare domains (e.g. Railway public domains) default to https://."""
    assert A2AChatBridge(a2a_url="my-app.up.railway.app").a2a_url == "https://my-app.up.railway.app"
    assert A2AChatBridge(a2a_url="a2a.railway.internal:8002").a2a_url == "http://a2a.railway.internal:8002"


def test_clean_a2a_chunks_filters_and_formats_raw_dicts() -> None:
    """Raw Python/JSON dict dumps are suppressed when prose exists or formatted cleanly."""
    raw = "{'findings': [{'checker': 'agency', 'evidence_text': \"Agency 'asliya' was not found.\", 'severity': 'high', 'source_url': 'https://www.slbfe.lk/'}]}"
    assert clean_a2a_chunks([raw, "Summary: Please verify with SLBFE 1989."]) == "Summary: Please verify with SLBFE 1989."

    formatted = clean_a2a_chunks([raw])
    assert "[HIGH] Agency 'asliya' was not found." in formatted
    assert "1989" in formatted
    assert "{'findings'" not in formatted


def test_telegram_bot_runner_commands_and_a2a_forwarding() -> None:
    """TelegramBotRunner handles /start, /reset, /agency, and plain messages."""
    sent_payloads: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        import json

        sent_payloads.append(json.loads(request.content.decode()))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    fake_a2a = _FakeA2AClient()
    bridge = A2AChatBridge(a2a_url="http://localhost:8002", client=fake_a2a)  # type: ignore[arg-type]
    runner = TelegramBotRunner(bot_token="123:ABC", bridge=bridge, http_client=mock_http)

    async def scenario() -> None:
        r1 = await runner.handle_update({"message": {"chat": {"id": 99}, "text": "/start"}})
        assert r1 == WELCOME_TEXT

        r2 = await runner.handle_update(
            {"message": {"chat": {"id": 99}, "text": "/agency Asialink"}}
        )
        assert r2 and "ASIALINK" in r2
        assert fake_a2a.requests[0].message.parts[0].text == "Check SLBFE agency: Asialink"

        r3 = await runner.handle_update({"message": {"chat": {"id": 99}, "text": "/reset"}})
        assert r3 and "reset" in r3.lower()
        await mock_http.aclose()

    asyncio.run(scenario())
    assert len(sent_payloads) == 3
    assert sent_payloads[0]["chat_id"] == 99
