"""Rate-limited multi-agent ADK chat endpoint."""

import os
from typing import Any, Optional

from fastapi import APIRouter, Request

from carrer_agent.api.schemas import AgentChatRequest
from carrer_agent.api.security import SlidingWindowRateLimiter, get_client_ip


def create_agent_router(rate_limiter: Optional[SlidingWindowRateLimiter] = None) -> APIRouter:
    """Create router for /agent/chat backed by the SafeMigrate coordinator."""
    limit = int(os.getenv("SAFEMIGRATE_RATE_LIMIT_PER_MIN", "30"))
    limiter = rate_limiter or SlidingWindowRateLimiter(max_requests=limit, window_seconds=60)
    router = APIRouter()

    @router.post("/agent/chat")
    async def agent_chat(req: AgentChatRequest, request: Request) -> dict[str, Any]:
        """Run the multi-agent SafeMigrate coordinator (local or RemoteA2aAgent)."""
        limiter.check(get_client_ip(request))

        from google.adk.runners import Runner
        from google.adk.sessions import InMemorySessionService
        from google.genai import types as genai_types

        from carrer_agent.agents.coordinator import get_default_coordinator

        session_service = InMemorySessionService()
        coordinator = get_default_coordinator()
        runner = Runner(
            agent=coordinator,
            app_name="safemigrate",
            session_service=session_service,
        )
        session = await session_service.create_session(
            app_name="safemigrate",
            user_id=req.user_id,
            session_id=req.session_id,
        )
        content = genai_types.Content(
            role="user",
            parts=[genai_types.Part.from_text(text=req.message)],
        )
        reply_parts: list[str] = []
        async for event in runner.run_async(
            user_id=req.user_id,
            session_id=session.id,
            new_message=content,
        ):
            if event.is_final_response() and event.content and event.content.parts:
                for part in event.content.parts:
                    if getattr(part, "text", None):
                        reply_parts.append(part.text)
        return {
            "session_id": session.id,
            "reply": "\n".join(reply_parts).strip(),
        }

    return router
