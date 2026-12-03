"""Telegram bot acting as an A2A client for the SafeMigrate coordinator."""

import argparse
import ast
import asyncio
import json
import logging
import os
from typing import Any, Optional
from uuid import uuid4

import httpx
from a2a import types
from a2a.client import Client, create_client
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

WELCOME_TEXT = (
    "Welcome to SafeMigrate (Sri Lanka Migrant Worker Verification).\n\n"
    "Send me any of the following:\n"
    "- Agency name, phone number, or SLBFE licence number\n"
    "- Job offer details (country, job title, salary, fee in LKR)\n"
    "- Contract clauses or WhatsApp/Facebook recruitment messages\n\n"
    "Commands:\n"
    "/agency <name> - Check a recruitment agency\n"
    "/reset - Start a fresh conversation\n"
    "/help - Show this help message"
)


def _parts_to_text(parts: Any) -> list[str]:
    texts: list[str] = []
    for part in parts or []:
        text = getattr(part, "text", "")
        if text:
            texts.append(text)
    return texts


def _parse_raw_dict_text(text: str) -> Optional[dict[str, Any]]:
    """Return parsed dict if text is a raw JSON or Python dict literal, else None."""
    stripped = text.strip()
    if not (stripped.startswith("{") and stripped.endswith("}")):
        return None
    for parser in (json.loads, ast.literal_eval):
        try:
            parsed = parser(stripped)
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            continue
    return None


def _format_raw_payload(payload: dict[str, Any]) -> str:
    """Convert a raw SafeMigrate tool/findings dict into a readable Telegram reply."""
    lines: list[str] = []
    findings = payload.get("findings")
    if isinstance(findings, list) and findings:
        for item in findings:
            if isinstance(item, dict):
                sev = str(item.get("severity", "info")).upper()
                ev = str(item.get("evidence_text") or item.get("label") or "").strip()
                src = str(item.get("source_url") or "").strip()
                if ev:
                    lines.append(f"[{sev}] {ev}" + (f"\nSource: {src}" if src else ""))
    elif payload.get("official_name"):
        lines.append(
            f"Agency: {payload['official_name']} (Licence {payload.get('license_no', 'N/A')}, "
            f"Status: {payload.get('status', 'unknown')})"
        )

    if not lines:
        return "Could not format the verification result. Please verify directly with SLBFE on 1989."

    lines.append("\nFor official verification or complaints, call SLBFE 24-hour hotline: 1989.")
    return "\n\n".join(lines)


def clean_a2a_chunks(chunks: list[str]) -> str:
    """Prefer human-readable A2A text and gracefully format raw dict dumps if needed."""
    prose: list[str] = []
    raw_dicts: list[dict[str, Any]] = []
    for chunk in chunks:
        parsed = _parse_raw_dict_text(chunk)
        if parsed is not None:
            raw_dicts.append(parsed)
        elif chunk.strip():
            prose.append(chunk.strip())

    if prose:
        return "\n\n".join(prose)
    if raw_dicts:
        return _format_raw_payload(raw_dicts[-1])
    return "Could not get a response from SafeMigrate. Please try again."


def extract_text_from_stream_response(event: types.StreamResponse) -> tuple[Optional[str], list[str]]:
    """Extract (context_id, text_chunks) from an A2A StreamResponse."""
    ctx_id: Optional[str] = None
    chunks: list[str] = []

    which = event.WhichOneof("payload") if hasattr(event, "WhichOneof") else None
    if which == "message":
        ctx_id = event.message.context_id or None
        chunks.extend(_parts_to_text(event.message.parts))
    elif which == "task":
        ctx_id = event.task.context_id or None
        if event.task.HasField("status") and event.task.status.HasField("message"):
            chunks.extend(_parts_to_text(event.task.status.message.parts))
        for artifact in event.task.artifacts:
            chunks.extend(_parts_to_text(artifact.parts))
    elif which == "status_update":
        ctx_id = event.status_update.context_id or None
        if event.status_update.HasField("status") and event.status_update.status.HasField("message"):
            chunks.extend(_parts_to_text(event.status_update.status.message.parts))
    elif which == "artifact_update":
        ctx_id = event.artifact_update.context_id or None
        if event.artifact_update.HasField("artifact"):
            chunks.extend(_parts_to_text(event.artifact_update.artifact.parts))

    return ctx_id, chunks


class A2AChatBridge:
    """Maintains per-chat A2A context IDs and sends messages to SafeMigrate A2A."""

    def __init__(
        self,
        a2a_url: Optional[str] = None,
        client: Optional[Client] = None,
    ) -> None:
        raw_url = (
            a2a_url or os.getenv("SAFEMIGRATE_A2A_URL", "http://localhost:8002")
        ).strip().rstrip("/")
        if raw_url and not raw_url.startswith(("http://", "https://")):
            scheme = "http://" if ("localhost" in raw_url or "127.0.0.1" in raw_url or ".internal" in raw_url) else "https://"
            raw_url = scheme + raw_url
        self.a2a_url = raw_url
        self._client = client
        self._contexts: dict[int, str] = {}

    async def _get_client(self) -> Client:
        if self._client is None:
            self._client = await create_client(self.a2a_url)
        return self._client

    def reset_chat(self, chat_id: int) -> None:
        """Clear the A2A conversation context for a Telegram chat."""
        self._contexts.pop(chat_id, None)

    async def send(self, chat_id: int, text: str) -> str:
        """Send a user message to the SafeMigrate A2A server and return its reply."""
        client = await self._get_client()
        msg = types.Message(
            message_id=uuid4().hex,
            context_id=self._contexts.get(chat_id, ""),
            role=types.Role.ROLE_USER,
            parts=[types.Part(text=text)],
        )
        request = types.SendMessageRequest(message=msg)

        collected: list[str] = []
        async for event in client.send_message(request):
            ctx_id, chunks = extract_text_from_stream_response(event)
            if ctx_id:
                self._contexts[chat_id] = ctx_id
            for chunk in chunks:
                if chunk not in collected:
                    collected.append(chunk)

        return clean_a2a_chunks(collected)


class TelegramBotRunner:
    """Long-polling Telegram Bot API adapter backed by A2AChatBridge."""

    def __init__(
        self,
        bot_token: str,
        bridge: A2AChatBridge,
        http_client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        self.bot_token = bot_token
        self.bridge = bridge
        self.base_url = f"https://api.telegram.org/bot{bot_token}"
        self._http = http_client

    async def _get_http(self) -> httpx.AsyncClient:
        if self._http is None:
            self._http = httpx.AsyncClient(timeout=35.0)
        return self._http

    async def send_message(self, chat_id: int, text: str) -> None:
        """Send a reply to Telegram, chunking at 4000 characters."""
        http = await self._get_http()
        chunks = [text[i : i + 4000] for i in range(0, len(text), 4000)] or [""]
        for chunk in chunks:
            resp = await http.post(
                f"{self.base_url}/sendMessage",
                json={"chat_id": chat_id, "text": chunk},
            )
            resp.raise_for_status()

    async def handle_update(self, update: dict[str, Any]) -> Optional[str]:
        """Process a single Telegram update object and return the sent reply."""
        message = update.get("message") or update.get("edited_message")
        if not isinstance(message, dict):
            return None

        chat = message.get("chat") or {}
        chat_id = chat.get("id")
        text = (message.get("text") or "").strip()
        if chat_id is None or not text:
            return None

        if text.startswith("/start") or text.startswith("/help"):
            reply = WELCOME_TEXT
        elif text.startswith("/reset"):
            self.bridge.reset_chat(int(chat_id))
            reply = "Conversation reset. Send an agency name, licence number, job ad, or contract question."
        else:
            query = text
            if text.startswith("/agency"):
                arg = text[len("/agency") :].strip()
                query = f"Check SLBFE agency: {arg}" if arg else "Help me check a recruitment agency."
            try:
                reply = await self.bridge.send(int(chat_id), query)
            except Exception as exc:
                logger.exception("A2A request failed for chat_id=%s", chat_id)
                reply = f"SafeMigrate A2A service error: {exc}"

        await self.send_message(int(chat_id), reply)
        return reply

    async def run_polling(self) -> None:
        """Continuously poll Telegram getUpdates until cancelled."""
        http = await self._get_http()
        offset = 0
        logger.info("Telegram bot polling started -> A2A %s", self.bridge.a2a_url)
        while True:
            try:
                resp = await http.get(
                    f"{self.base_url}/getUpdates",
                    params={"offset": offset, "timeout": 25},
                )
                resp.raise_for_status()
                data = resp.json()
                for update in data.get("result", []):
                    offset = max(offset, int(update.get("update_id", 0)) + 1)
                    await self.handle_update(update)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Error in Telegram polling loop; retrying in 3s")
                await asyncio.sleep(3)


def cli_main() -> None:
    """CLI entry point for `uv run safemigrate-telegram`."""
    parser = argparse.ArgumentParser(description="Run SafeMigrate Telegram A2A client bot.")
    parser.add_argument(
        "--a2a-url",
        default=os.getenv("SAFEMIGRATE_A2A_URL", "http://localhost:8002"),
        help="SafeMigrate A2A server base URL (default: http://localhost:8002).",
    )
    args = parser.parse_args()

    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not token or token == "your-telegram-bot-token-here":
        raise SystemExit("TELEGRAM_BOT_TOKEN is not set. Add it to .env or environment variables.")

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    bridge = A2AChatBridge(a2a_url=args.a2a_url)
    runner = TelegramBotRunner(bot_token=token, bridge=bridge)
    try:
        asyncio.run(runner.run_polling())
    except KeyboardInterrupt:
        pass
