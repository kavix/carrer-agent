"""Channel webhook adapters (WhatsApp Cloud API)."""

import json
from typing import Any, Optional

from fastapi import APIRouter, Header, HTTPException, Request, status

from carrer_agent.api.schemas import FullCheckRequest
from carrer_agent.api.security import verify_whatsapp_signature
from carrer_agent.repositories import SafeMigrateRepository
from carrer_agent.services.verification_service import run_full_check


def create_webhooks_router(repo: SafeMigrateRepository) -> APIRouter:
    """Create router for external messaging channel webhooks."""
    router = APIRouter(prefix="/webhook")

    @router.post("/whatsapp")
    async def whatsapp_webhook(
        request: Request,
        x_hub_signature_256: Optional[str] = Header(default=None, alias="X-Hub-Signature-256"),
    ) -> dict[str, Any]:
        """WhatsApp Cloud API webhook adapter with optional HMAC signature verification."""
        raw_body = await request.body()
        if not verify_whatsapp_signature(raw_body, x_hub_signature_256):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invalid WhatsApp webhook signature.",
            )

        payload = json.loads(raw_body.decode("utf-8")) if raw_body else {}
        text = ""
        try:
            entry = payload.get("entry", [])[0]
            change = entry.get("changes", [])[0]
            msg = change.get("value", {}).get("messages", [])[0]
            text = msg.get("text", {}).get("body", "")
        except (IndexError, AttributeError, TypeError):
            text = str(payload.get("text", ""))

        res = run_full_check(repo, FullCheckRequest(message_text=text, channel="whatsapp"))
        return {"received_text": bool(text), "result": res}

    return router
