"""Verification check and feedback endpoints."""

from typing import Any

from fastapi import APIRouter, HTTPException

from carrer_agent.api.schemas import (
    AgencyCheckRequest,
    FeedbackRequest,
    FeeCheckRequest,
    FullCheckRequest,
)
from carrer_agent.repositories import SafeMigrateRepository
from carrer_agent.services.verification_service import (
    run_agency_check,
    run_fee_check,
    run_full_check,
)


def create_checks_router(repo: SafeMigrateRepository) -> APIRouter:
    """Create router for deterministic agency, fee, full checks, and feedback."""
    router = APIRouter()

    @router.get("/agencies/{agency_id}")
    def get_agency(agency_id: str) -> dict[str, Any]:
        agency = repo.get_agency_by_id(agency_id)
        if agency is None:
            raise HTTPException(status_code=404, detail="Agency not found")
        return agency.model_dump(mode="json")

    @router.post("/check/agency")
    def check_agency_endpoint(req: AgencyCheckRequest) -> dict[str, Any]:
        return run_agency_check(repo, req)

    @router.post("/check/fee")
    def check_fee_endpoint(req: FeeCheckRequest) -> dict[str, Any]:
        return run_fee_check(repo, req)

    @router.post("/check/full")
    def full_check_endpoint(req: FullCheckRequest) -> dict[str, Any]:
        return run_full_check(repo, req)

    @router.post("/feedback")
    def submit_feedback(req: FeedbackRequest) -> dict[str, Any]:
        fb_id = repo.record_feedback(req.check_id, helpful=req.helpful, comment=req.comment)
        return {"feedback_id": fb_id, "status": "recorded"}

    return router
