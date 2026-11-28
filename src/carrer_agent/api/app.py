"""FastAPI gateway for SafeMigrate web chat, WhatsApp webhooks, and admin stats."""

from typing import Any, Optional

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from carrer_agent.ingestion import ingest_slbfe_all
from carrer_agent.models.schemas import ContractExtractionResult, Finding
from carrer_agent.observability import configure_tracing, trace_agent_step
from carrer_agent.repositories import SafeMigrateRepository, get_repository
from carrer_agent.repositories.seed_data import SLBFE_AGENCY_SOURCE, SLBFE_CHARTER_SOURCE
from carrer_agent.tools.agency import check_license_validity, lookup_agency
from carrer_agent.tools.contract import apply_contract_rules, cross_check_consistency
from carrer_agent.tools.safety import detect_emergency_signal, find_contact
from carrer_agent.tools.scoring import calculate_risk_score, create_handoff_summary
from carrer_agent.tools.vacancy_fee import (
    check_fee,
    detect_scam_patterns,
    lookup_vacancy,
)


class AgencyCheckRequest(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None
    channel: str = "api"
    language: str = "en"


class FeeCheckRequest(BaseModel):
    country: str
    job_category: str
    amount_lkr: float
    channel: str = "api"
    language: str = "en"


class FullCheckRequest(BaseModel):
    message_text: str = ""
    agency_name: Optional[str] = None
    agency_phone: Optional[str] = None
    country: Optional[str] = None
    job_title: Optional[str] = None
    employer: Optional[str] = None
    fee_lkr: Optional[float] = None
    contract: Optional[ContractExtractionResult] = None
    channel: str = "web"
    language: str = "en"


class FeedbackRequest(BaseModel):
    check_id: int
    helpful: bool
    comment: Optional[str] = None


def create_app(repository: Optional[SafeMigrateRepository] = None) -> FastAPI:
    """Create the SafeMigrate FastAPI application."""
    app = FastAPI(
        title="SafeMigrate API",
        version="0.1.0",
        description="Sri Lanka Migrant Worker Recruitment Checker API",
    )
    repo = repository or get_repository()
    configure_tracing()

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "safemigrate"}

    @app.get("/agencies/{agency_id}")
    def get_agency(agency_id: str) -> dict[str, Any]:
        agency = repo.get_agency_by_id(agency_id)
        if agency is None:
            raise HTTPException(status_code=404, detail="Agency not found")
        return agency.model_dump(mode="json")

    @app.post("/check/agency")
    def check_agency_endpoint(req: AgencyCheckRequest) -> dict[str, Any]:
        res = lookup_agency(repo, name=req.name, phone=req.phone, address=req.address)
        findings: list[Finding] = []
        if res.match_status == "not_found":
            findings.append(
                Finding(
                    checker="agency",
                    label="agency_not_found",
                    severity="high",
                    points=40,
                    evidence_text="Agency was not found on the official SLBFE list.",
                    source_url=SLBFE_AGENCY_SOURCE,
                )
            )
        elif res.phone_mismatch:
            findings.append(
                Finding(
                    checker="agency",
                    label="clone_agency_phone_mismatch",
                    severity="critical",
                    points=50,
                    evidence_text="Name matches an official agency, but phone number does not.",
                    source_url=res.source_url or SLBFE_AGENCY_SOURCE,
                )
            )
        if res.agency_id:
            lic = check_license_validity(repo, res.agency_id)
            if lic and lic.status in ("suspended", "cancelled"):
                findings.append(
                    Finding(
                        checker="license",
                        label="agency_suspended_or_cancelled",
                        severity="critical",
                        points=60,
                        evidence_text=f"License status is {lic.status}.",
                        source_url=lic.source_url,
                    )
                )
            elif lic and lic.status == "expired":
                findings.append(
                    Finding(
                        checker="license",
                        label="agency_license_expired",
                        severity="high",
                        points=30,
                        evidence_text=f"License expired on {lic.expires_on.isoformat()}.",
                        source_url=lic.source_url,
                    )
                )

        verdict = calculate_risk_score(findings)
        check_id = repo.record_check(
            verdict, channel=req.channel, language=req.language, input_type="agency"
        )
        return {
            "check_id": check_id,
            "agency": res.model_dump(mode="json"),
            "verdict": verdict.model_dump(mode="json"),
        }

    @app.post("/check/fee")
    def check_fee_endpoint(req: FeeCheckRequest) -> dict[str, Any]:
        fee_res = check_fee(
            repo,
            country=req.country,
            job_category=req.job_category,
            amount_lkr=req.amount_lkr,
        )
        findings: list[Finding] = []
        missing = fee_res.status == "could_not_verify"
        if fee_res.status == "above_limit":
            findings.append(
                Finding(
                    checker="fee",
                    label="fee_above_limit",
                    severity="high",
                    points=30,
                    evidence_text=(
                        f"Demanded fee ({req.amount_lkr:,.0f} LKR) exceeds published maximum "
                        f"({fee_res.max_fee_lkr:,.0f} LKR)."
                    ),
                    source_url=fee_res.source_url or SLBFE_CHARTER_SOURCE,
                )
            )
        verdict = calculate_risk_score(findings, missing_key_data=missing)
        check_id = repo.record_check(
            verdict, channel=req.channel, language=req.language, input_type="fee"
        )
        return {
            "check_id": check_id,
            "fee": fee_res.model_dump(mode="json"),
            "verdict": verdict.model_dump(mode="json"),
        }

    @app.post("/check/full")
    def full_check_endpoint(req: FullCheckRequest) -> dict[str, Any]:
        lang = req.language if req.language in ("si", "ta", "en") else "en"
        emergency = detect_emergency_signal(req.message_text, language=lang)
        if emergency.is_emergency:
            contacts = find_contact(
                repo,
                situation=emergency.situation_type or "abroad_distress",
                location=req.country,
            )
            return {
                "mode": "emergency_help",
                "emergency": emergency.model_dump(mode="json"),
                "contacts": [c.model_dump(mode="json") for c in contacts],
            }

        findings: list[Finding] = []
        missing_key_data = False
        agency_res = None

        if req.agency_name or req.agency_phone:
            agency_res = lookup_agency(repo, name=req.agency_name, phone=req.agency_phone)
            if agency_res.match_status == "not_found":
                findings.append(
                    Finding(
                        checker="agency",
                        label="agency_not_found",
                        severity="high",
                        points=40,
                        evidence_text="Agency not found on SLBFE list.",
                        source_url=SLBFE_AGENCY_SOURCE,
                    )
                )
            elif agency_res.status in ("suspended", "cancelled"):
                findings.append(
                    Finding(
                        checker="agency",
                        label="agency_suspended_or_cancelled",
                        severity="critical",
                        points=60,
                        evidence_text=f"Agency status is {agency_res.status}.",
                        source_url=agency_res.source_url or SLBFE_AGENCY_SOURCE,
                    )
                )
            findings.extend(cross_check_consistency(agency=agency_res))

        if req.country and req.job_title:
            vac = lookup_vacancy(
                repo,
                country=req.country,
                job_title=req.job_title,
                employer=req.employer,
                agency_id=agency_res.agency_id if agency_res else None,
            )
            if not vac.found:
                findings.append(
                    Finding(
                        checker="vacancy",
                        label="vacancy_not_found",
                        severity="warning",
                        points=25,
                        evidence_text="No approved SLBFE job order matched.",
                        source_url=SLBFE_AGENCY_SOURCE,
                    )
                )

        if req.fee_lkr is not None and req.country and req.job_title:
            fee_res = check_fee(
                repo, country=req.country, job_category=req.job_title, amount_lkr=req.fee_lkr
            )
            if fee_res.status == "above_limit":
                findings.append(
                    Finding(
                        checker="fee",
                        label="fee_above_limit",
                        severity="high",
                        points=30,
                        evidence_text=f"Fee {req.fee_lkr:,.0f} LKR exceeds max {fee_res.max_fee_lkr:,.0f} LKR.",
                        source_url=fee_res.source_url or SLBFE_CHARTER_SOURCE,
                    )
                )
            elif fee_res.status == "could_not_verify":
                missing_key_data = True

        if req.message_text:
            findings.extend(detect_scam_patterns(req.message_text))

        if req.contract is not None:
            c_findings, c_missing = apply_contract_rules(
                repo, req.contract, country=req.country
            )
            findings.extend(c_findings)
            missing_key_data = missing_key_data or c_missing

        verdict = calculate_risk_score(findings, missing_key_data=missing_key_data)
        contacts = find_contact(repo, situation="verify_agency", location=req.country)
        summary = create_handoff_summary(
            verdict, contacts, agency_name=req.agency_name, country=req.country
        )
        check_id = repo.record_check(
            verdict, channel=req.channel, language=req.language, input_type="full"
        )
        return {
            "mode": "verification",
            "check_id": check_id,
            "verdict": verdict.model_dump(mode="json"),
            "handoff": summary.model_dump(mode="json"),
        }

    @app.post("/feedback")
    def submit_feedback(req: FeedbackRequest) -> dict[str, Any]:
        fb_id = repo.record_feedback(req.check_id, helpful=req.helpful, comment=req.comment)
        return {"feedback_id": fb_id, "status": "recorded"}

    @app.get("/admin/stats")
    def admin_stats() -> dict[str, Any]:
        return repo.get_stats()

    @app.post("/admin/ingest")
    def admin_ingest(letters: str = "A", include_vacancies: bool = True) -> dict[str, Any]:
        with trace_agent_step("safemigrate.admin_ingest", {"letters": letters}):
            summary = ingest_slbfe_all(
                repository=repo,  # type: ignore[arg-type]
                letters=letters,
                include_vacancies=include_vacancies,
            )
            return summary.model_dump(mode="json")

    @app.post("/webhook/whatsapp")
    def whatsapp_webhook(payload: dict[str, Any]) -> dict[str, Any]:
        """Minimal WhatsApp Cloud API webhook adapter routing to emergency/scam check."""
        text = ""
        try:
            entry = payload.get("entry", [])[0]
            change = entry.get("changes", [])[0]
            msg = change.get("value", {}).get("messages", [])[0]
            text = msg.get("text", {}).get("body", "")
        except (IndexError, AttributeError, TypeError):
            text = str(payload.get("text", ""))

        res = full_check_endpoint(FullCheckRequest(message_text=text, channel="whatsapp"))
        return {"received_text": bool(text), "result": res}

    return app


app = create_app()
