"""Deterministic verification orchestration services."""

from typing import Any

from carrer_agent.api.schemas import AgencyCheckRequest, FeeCheckRequest, FullCheckRequest
from carrer_agent.models.schemas import Finding
from carrer_agent.repositories import SafeMigrateRepository
from carrer_agent.tools.agency import check_license_validity, lookup_agency
from carrer_agent.tools.contract import apply_contract_rules, cross_check_consistency
from carrer_agent.tools.findings import (
    build_agency_findings,
    build_fee_findings,
    build_license_findings,
    build_vacancy_findings,
)
from carrer_agent.tools.safety import detect_emergency_signal, find_contact
from carrer_agent.tools.scoring import calculate_risk_score, create_handoff_summary
from carrer_agent.tools.vacancy_fee import (
    check_fee,
    detect_scam_patterns,
    lookup_vacancy,
)


def run_agency_check(repo: SafeMigrateRepository, req: AgencyCheckRequest) -> dict[str, Any]:
    """Run deterministic agency & licence verification and record an anonymized audit."""
    res = lookup_agency(repo, name=req.name, phone=req.phone, address=req.address)
    findings = build_agency_findings(res, queried_label=req.name or req.phone)
    if res.agency_id and res.status == "active":
        findings.extend(build_license_findings(check_license_validity(repo, res.agency_id)))

    verdict = calculate_risk_score(findings)
    check_id = repo.record_check(
        verdict, channel=req.channel, language=req.language, input_type="agency"
    )
    return {
        "check_id": check_id,
        "agency": res.model_dump(mode="json"),
        "verdict": verdict.model_dump(mode="json"),
    }


def run_fee_check(repo: SafeMigrateRepository, req: FeeCheckRequest) -> dict[str, Any]:
    """Run deterministic fee limit verification and record an anonymized audit."""
    fee_res = check_fee(
        repo,
        country=req.country,
        job_category=req.job_category,
        amount_lkr=req.amount_lkr,
    )
    findings = build_fee_findings(fee_res, req.amount_lkr)
    verdict = calculate_risk_score(findings, missing_key_data=fee_res.status == "could_not_verify")
    check_id = repo.record_check(
        verdict, channel=req.channel, language=req.language, input_type="fee"
    )
    return {
        "check_id": check_id,
        "fee": fee_res.model_dump(mode="json"),
        "verdict": verdict.model_dump(mode="json"),
    }


def run_full_check(repo: SafeMigrateRepository, req: FullCheckRequest) -> dict[str, Any]:
    """Run emergency triage, agency/vacancy/fee/scam/contract checks, and scoring."""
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
        findings.extend(
            build_agency_findings(agency_res, queried_label=req.agency_name or req.agency_phone)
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
        findings.extend(build_vacancy_findings(vac, req.country, req.job_title))

    if req.fee_lkr is not None and req.country and req.job_title:
        fee_res = check_fee(
            repo, country=req.country, job_category=req.job_title, amount_lkr=req.fee_lkr
        )
        findings.extend(build_fee_findings(fee_res, req.fee_lkr))
        if fee_res.status == "could_not_verify":
            missing_key_data = True

    if req.message_text:
        findings.extend(detect_scam_patterns(req.message_text))

    if req.contract is not None:
        c_findings, c_missing = apply_contract_rules(repo, req.contract, country=req.country)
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
