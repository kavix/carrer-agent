"""Protected administrative and SLBFE ingestion endpoints."""

from typing import Any

from fastapi import APIRouter, Depends

from carrer_agent.api.security import require_admin_key
from carrer_agent.ingestion import ingest_slbfe_all
from carrer_agent.repositories import SafeMigrateRepository


def create_admin_router(repo: SafeMigrateRepository) -> APIRouter:
    """Create router for admin stats and live SLBFE ingestion."""
    router = APIRouter(prefix="/admin", dependencies=[Depends(require_admin_key)])

    @router.get("/stats")
    def admin_stats() -> dict[str, Any]:
        return repo.get_stats()

    @router.post("/ingest")
    def admin_ingest(letters: str = "A", include_vacancies: bool = True) -> dict[str, Any]:
        summary = ingest_slbfe_all(
            repository=repo,  # type: ignore[arg-type]
            letters=letters,
            include_vacancies=include_vacancies,
        )
        return summary.model_dump(mode="json")

    return router
