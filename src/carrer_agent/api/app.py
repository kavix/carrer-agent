"""FastAPI gateway wiring modular routers, security middleware, and A2A."""

from typing import Optional

from fastapi import FastAPI

from carrer_agent.api.routers.admin import create_admin_router
from carrer_agent.api.routers.agent import create_agent_router
from carrer_agent.api.routers.checks import create_checks_router
from carrer_agent.api.routers.webhooks import create_webhooks_router
from carrer_agent.api.schemas import (
    AgencyCheckRequest,
    AgentChatRequest,
    FeedbackRequest,
    FeeCheckRequest,
    FullCheckRequest,
)
from carrer_agent.api.security import SecurityHeadersMiddleware, SlidingWindowRateLimiter
from carrer_agent.repositories import SafeMigrateRepository, get_repository

__all__ = [
    "AgencyCheckRequest",
    "AgentChatRequest",
    "FeedbackRequest",
    "FeeCheckRequest",
    "FullCheckRequest",
    "app",
    "create_app",
]


def create_app(
    repository: Optional[SafeMigrateRepository] = None,
    mount_a2a: bool = True,
    rate_limiter: Optional[SlidingWindowRateLimiter] = None,
) -> FastAPI:
    """Create the SafeMigrate FastAPI application."""
    a2a_lifespan = None
    if mount_a2a:
        from carrer_agent.a2a_server import create_safemigrate_a2a_app

        a2a_lifespan = getattr(create_safemigrate_a2a_app().router, "lifespan_context", None)

    app = FastAPI(
        title="SafeMigrate API",
        version="0.1.0",
        description="Sri Lanka Migrant Worker Recruitment Checker API",
        lifespan=a2a_lifespan,
    )
    app.add_middleware(SecurityHeadersMiddleware)

    repo = repository or get_repository()

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "safemigrate"}

    app.include_router(create_checks_router(repo))
    app.include_router(create_admin_router(repo))
    app.include_router(create_agent_router(rate_limiter=rate_limiter))
    app.include_router(create_webhooks_router(repo))

    return app


app = create_app()
