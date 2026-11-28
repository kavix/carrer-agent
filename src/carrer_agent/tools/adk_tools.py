"""Google ADK tool wrappers around SafeMigrate's deterministic checkers.

Each function accepts plain JSON-serializable arguments and returns a dict so
Gemini via Google ADK can invoke them reliably without hallucinating facts.
Every checker tool also returns a deterministic `findings` list ready to pass
directly into `calculate_risk_score_tool`.
"""

from typing import Any, Optional

from carrer_agent.models.schemas import ContractExtractionResult, Finding, SeverityLevel
from carrer_agent.repositories import SafeMigrateRepository, get_repository
from carrer_agent.repositories.seed_data import (
    SLBFE_AGENCY_SOURCE,
    SLBFE_CHARTER_SOURCE,
)
from carrer_agent.tools.agency import check_license_validity, lookup_agency
from carrer_agent.tools.contract import apply_contract_rules
from carrer_agent.tools.jev_decisions import (
    jev_screen_scam_signals,
    jev_triage_message,
)
from carrer_agent.tools.safety import detect_emergency_signal, find_contact
from carrer_agent.tools.scoring import calculate_risk_score, create_handoff_summary
from carrer_agent.tools.vacancy_fee import (
    check_fee,
    detect_scam_patterns,
    lookup_vacancy,
)

_DEFAULT_REPO: SafeMigrateRepository = get_repository()
_VALID_SEVERITIES: set[str] = {"info", "warning", "high", "critical"}


def _coerce_finding(item: dict[str, Any]) -> Finding:
    """Safely coerce a finding dict into a valid Finding model."""
    raw_severity = str(item.get("severity", "warning")).strip().lower()
    severity: SeverityLevel = (
        raw_severity if raw_severity in _VALID_SEVERITIES else "warning"  # type: ignore[assignment]
    )

    raw_points = item.get("points", 0)
    if isinstance(raw_points, int):
        points = raw_points
    elif isinstance(raw_points, float):
        points = int(raw_points)
    else:
        points = 0

    evidence = item.get("evidence_text")
    if not evidence:
        if isinstance(raw_points, list):
            evidence = "; ".join(str(x) for x in raw_points)
        else:
            evidence = str(item.get("description") or item.get("label") or "Unspecified finding.")

    return Finding(
        checker=str(item.get("checker") or "general"),
        label=str(item.get("label") or "unspecified_finding"),
        severity=severity,
        points=points,
        evidence_text=str(evidence),
        source_url=str(item.get("source_url") or SLBFE_AGENCY_SOURCE),
        source_date=str(item["source_date"]) if item.get("source_date") else None,
    )


def check_emergency_signal_tool(message_text: str, language: str = "en") -> dict:
    """Check if a worker message indicates an urgent emergency abroad.

    Combines fast deterministic keyword rules with Jev System-1 classification
    (when TYPESAFE_API_KEY is configured) to catch paraphrased distress, plus
    intent and language triage. Call this FIRST on every user message.

    Args:
        message_text: The worker's message text.
        language: Language code ('si', 'ta', or 'en').

    Returns:
        Dict with is_emergency, situation_type, matched_signals, intent,
        detected_language, and used_jev.
    """
    lang = language if language in ("si", "ta", "en") else "en"
    keyword_res = detect_emergency_signal(message_text, language=lang)
    jev_res = jev_triage_message(message_text)

    is_emergency = keyword_res.is_emergency or jev_res.is_emergency
    situation_type = keyword_res.situation_type or jev_res.emergency_type

    return {
        "is_emergency": is_emergency,
        "situation_type": situation_type,
        "matched_signals": keyword_res.matched_signals,
        "intent": jev_res.intent,
        "detected_language": jev_res.language if jev_res.used_jev else lang,
        "used_jev": jev_res.used_jev,
        "emergency_probability": jev_res.emergency_probability,
    }


def lookup_agency_tool(
    name: Optional[str] = None,
    phone: Optional[str] = None,
    address: Optional[str] = None,
) -> dict:
    """Look up a recruitment agency in the official SLBFE dataset.

    Args:
        name: Agency name (supports typos, Sinhala/Tamil aliases).
        phone: Agency phone number.
        address: Optional agency address.

    Returns:
        Dict with match_status, official_name, license_no, status,
        phone_mismatch (clone detection), owner_overlap_warning, source_url,
        and deterministic `findings` ready for `calculate_risk_score_tool`.
    """
    res = lookup_agency(_DEFAULT_REPO, name=name, phone=phone, address=address)
    findings: list[Finding] = []
    source_date = res.last_updated.isoformat() if res.last_updated else None
    source_url = res.source_url or SLBFE_AGENCY_SOURCE

    if res.match_status == "not_found":
        findings.append(
            Finding(
                checker="agency",
                label="agency_not_found",
                severity="high",
                points=40,
                evidence_text=(
                    f"Agency '{name or phone or 'unknown'}' was not found on the official SLBFE list."
                ),
                source_url=SLBFE_AGENCY_SOURCE,
            )
        )
    else:
        if res.phone_mismatch:
            findings.append(
                Finding(
                    checker="agency",
                    label="clone_agency_phone_mismatch",
                    severity="critical",
                    points=50,
                    evidence_text=(
                        f"Name resembles '{res.official_name}' ({res.license_no}), "
                        f"but the phone number does not match official SLBFE records "
                        f"({', '.join(res.official_phones)})."
                    ),
                    source_url=source_url,
                    source_date=source_date,
                )
            )
        if res.status in ("suspended", "cancelled"):
            findings.append(
                Finding(
                    checker="agency",
                    label="agency_suspended_or_cancelled",
                    severity="critical",
                    points=60,
                    evidence_text=f"Agency '{res.official_name}' license status is {res.status}.",
                    source_url=source_url,
                    source_date=source_date,
                )
            )
        elif res.status == "expired":
            findings.append(
                Finding(
                    checker="agency",
                    label="agency_license_expired",
                    severity="high",
                    points=30,
                    evidence_text=f"Agency '{res.official_name}' license has expired.",
                    source_url=source_url,
                    source_date=source_date,
                )
            )
        if res.owner_overlap_warning:
            findings.append(
                Finding(
                    checker="agency",
                    label="cancelled_owner_overlap",
                    severity="high",
                    points=40,
                    evidence_text=res.owner_overlap_warning,
                    source_url=source_url,
                    source_date=source_date,
                )
            )

    data = res.model_dump(mode="json")
    data["findings"] = [f.model_dump(mode="json") for f in findings]
    return data


def check_license_validity_tool(agency_id: str) -> dict:
    """Check whether a matched agency's SLBFE license is active, expired, or suspended.

    Args:
        agency_id: The agency_id returned by lookup_agency_tool.

    Returns:
        Dict with status, issued_on, expires_on, days_until_expiry, source_url,
        and `findings`.
    """
    res = check_license_validity(_DEFAULT_REPO, agency_id=agency_id)
    if res is None:
        return {"found": False, "agency_id": agency_id, "findings": []}

    findings: list[Finding] = []
    if res.status in ("suspended", "cancelled"):
        findings.append(
            Finding(
                checker="license",
                label="license_suspended_or_cancelled",
                severity="critical",
                points=60,
                evidence_text=f"License status is {res.status} (expired/updated {res.expires_on}).",
                source_url=res.source_url,
                source_date=res.last_updated.isoformat(),
            )
        )
    elif res.status == "expired":
        findings.append(
            Finding(
                checker="license",
                label="license_expired",
                severity="high",
                points=30,
                evidence_text=f"License expired on {res.expires_on.isoformat()}.",
                source_url=res.source_url,
                source_date=res.last_updated.isoformat(),
            )
        )

    data = {"found": True, **res.model_dump(mode="json")}
    data["findings"] = [f.model_dump(mode="json") for f in findings]
    return data


def lookup_vacancy_tool(
    country: str,
    job_title: str,
    employer: Optional[str] = None,
    agency_id: Optional[str] = None,
) -> dict:
    """Check if an advertised job matches an approved SLBFE job order.

    Args:
        country: Destination country (e.g., 'UAE', 'Saudi Arabia', 'Qatar', 'Kuwait').
        job_title: Advertised job title or category.
        employer: Optional foreign employer name.
        agency_id: Optional matched SLBFE agency ID.

    Returns:
        Dict with found flag, matched_job_orders, source_url, last_updated, and `findings`.
    """
    res = lookup_vacancy(
        _DEFAULT_REPO,
        country=country,
        job_title=job_title,
        employer=employer,
        agency_id=agency_id,
    )
    findings: list[Finding] = []
    if not res.found:
        findings.append(
            Finding(
                checker="vacancy",
                label="vacancy_not_found",
                severity="warning",
                points=25,
                evidence_text=(
                    f"No approved SLBFE job order found for '{job_title}' in {country}."
                ),
                source_url=SLBFE_AGENCY_SOURCE,
            )
        )
    data = res.model_dump(mode="json")
    data["findings"] = [f.model_dump(mode="json") for f in findings]
    return data


def check_fee_tool(country: str, job_category: str, amount_lkr: float) -> dict:
    """Compare a demanded recruitment fee against the published SLBFE maximum.

    Args:
        country: Destination country.
        job_category: Job category (e.g., 'Hospitality', 'Construction', 'Domestic Work').
        amount_lkr: Fee demanded from the worker in Sri Lankan Rupees (LKR).

    Returns:
        Dict with status ('within_limit', 'above_limit', 'could_not_verify'),
        max_fee_lkr, difference_lkr, effective_date, outdated_warning, source_url,
        and `findings`.
    """
    res = check_fee(
        _DEFAULT_REPO,
        country=country,
        job_category=job_category,
        amount_lkr=amount_lkr,
    )
    findings: list[Finding] = []
    if res.status == "above_limit":
        findings.append(
            Finding(
                checker="fee",
                label="fee_above_limit",
                severity="high",
                points=30,
                evidence_text=(
                    f"Demanded fee ({amount_lkr:,.0f} LKR) exceeds published maximum "
                    f"({res.max_fee_lkr:,.0f} LKR, effective {res.effective_date})."
                ),
                source_url=res.source_url or SLBFE_CHARTER_SOURCE,
                source_date=res.effective_date.isoformat() if res.effective_date else None,
            )
        )
    data = res.model_dump(mode="json")
    data["findings"] = [f.model_dump(mode="json") for f in findings]
    return data


def detect_scam_patterns_tool(text: str) -> dict:
    """Scan job ad or chat text for known recruitment scam patterns.

    Combines deterministic regex/keyword rules with Jev System-1 semantic
    scam and prompt-injection screening (when TYPESAFE_API_KEY is configured).

    Args:
        text: Raw advertisement or chat text.

    Returns:
        Dict with `findings` list and `prompt_injection_detected` flag.
    """
    findings = detect_scam_patterns(text)
    jev_screen = jev_screen_scam_signals(text)
    combined = [*findings, *jev_screen.findings]
    return {
        "findings": [f.model_dump(mode="json") for f in combined],
        "prompt_injection_detected": jev_screen.prompt_injection_detected,
        "used_jev": jev_screen.used_jev,
    }


def check_contract_terms_tool(
    country: Optional[str] = None,
    job_title: Optional[str] = None,
    monthly_salary: Optional[float] = None,
    working_hours_per_day: Optional[float] = None,
    passport_retention_clause: Optional[bool] = None,
    salary_deductions: Optional[str] = None,
    unreadable_pages: Optional[list[int]] = None,
) -> dict:
    """Evaluate extracted contract terms against country labour rules.

    Args:
        country: Destination country.
        job_title: Job title stated in the contract.
        monthly_salary: Monthly salary amount (None if missing/unreadable).
        working_hours_per_day: Daily working hours.
        passport_retention_clause: True if contract allows holding the passport.
        salary_deductions: Description of any salary deductions.
        unreadable_pages: List of page numbers that were too blurry to read.

    Returns:
        Dict with `findings` list and `missing_key_data` flag.
    """
    contract = ContractExtractionResult(
        country=country,
        job_title=job_title,
        monthly_salary=monthly_salary,
        working_hours_per_day=working_hours_per_day,
        passport_retention_clause=passport_retention_clause,
        salary_deductions=salary_deductions,
        unreadable_pages=unreadable_pages or [],
    )
    findings, missing = apply_contract_rules(_DEFAULT_REPO, contract, country=country)
    return {
        "missing_key_data": missing,
        "findings": [f.model_dump(mode="json") for f in findings],
    }


def cross_validate_findings_tool(
    findings: Optional[list[dict[str, Any]]] = None,
    offered_salary: Optional[float] = None,
    demanded_fee_lkr: Optional[float] = None,
    country: Optional[str] = None,
    job_title: Optional[str] = None,
    agency_id: Optional[str] = None,
) -> dict:
    """Cross-validate findings from specialist agents against SLBFE job orders.

    Deduplicates findings, checks that every finding has a source citation,
    and cross-checks salary/fee/vacancies against matched SLBFE job orders.
    """
    deduped: dict[tuple[str, str], Finding] = {}
    for item in findings or []:
        parsed = _coerce_finding(item)
        deduped[(parsed.checker, parsed.label)] = parsed

    if country and job_title:
        vac = lookup_vacancy(_DEFAULT_REPO, country=country, job_title=job_title, agency_id=agency_id)
        if vac.found and vac.matched_job_orders:
            from carrer_agent.models.schemas import AdExtractionResult
            from carrer_agent.tools.contract import cross_check_consistency

            ad_stub = AdExtractionResult(advertised_salary=offered_salary) if offered_salary else None
            for extra in cross_check_consistency(
                ad=ad_stub,
                job_order=vac.matched_job_orders[0],
                demanded_fee_lkr=demanded_fee_lkr,
            ):
                deduped[(extra.checker, extra.label)] = extra

    validated = list(deduped.values())
    missing_citations = [f.label for f in validated if not f.source_url]
    return {
        "validated_findings": [f.model_dump(mode="json") for f in validated],
        "missing_citations": missing_citations,
    }


def calculate_risk_score_tool(
    findings: Optional[list[dict[str, Any]]] = None,
    missing_key_data: bool = False,
) -> dict:
    """Compute the final deterministic verdict from collected findings.

    Pass the exact `findings` dicts returned by `lookup_agency_tool`,
    `check_license_validity_tool`, `lookup_vacancy_tool`, `check_fee_tool`,
    `detect_scam_patterns_tool`, and `check_contract_terms_tool`.

    Args:
        findings: List of finding dicts returned by the checker tools.
        missing_key_data: True if critical fields could not be verified.

    Returns:
        Dict with verdict, score, critical_override, and findings.
    """
    parsed = [_coerce_finding(item) for item in (findings or [])]
    return calculate_risk_score(parsed, missing_key_data=missing_key_data).model_dump(
        mode="json"
    )


def find_contact_tool(situation: str, location: Optional[str] = None) -> dict:
    """Return verified official contacts (SLBFE 1989, embassies, CID).

    Args:
        situation: Situation key such as 'verify_agency', 'report_scam',
            'passport_held_abroad', or 'abroad_distress'.
        location: Optional destination country.

    Returns:
        Dict with list of verified official contacts.
    """
    contacts = find_contact(_DEFAULT_REPO, situation=situation, location=location)
    return {"contacts": [c.model_dump(mode="json") for c in contacts]}


def create_handoff_summary_tool(
    verdict_dict: dict,
    situation: str = "report_scam",
    agency_name: Optional[str] = None,
    country: Optional[str] = None,
) -> dict:
    """Create a privacy-safe handoff summary for SLBFE 1989 or NGO advisors.

    Args:
        verdict_dict: Result dict from calculate_risk_score_tool.
        situation: Situation key for selecting official contacts.
        agency_name: Optional agency name checked.
        country: Optional destination country.

    Returns:
        Dict with summary_text and recommended_contacts.
    """
    from carrer_agent.models.schemas import RiskVerdict

    verdict = RiskVerdict.model_validate(verdict_dict)
    contacts = find_contact(_DEFAULT_REPO, situation=situation, location=country)
    summary = create_handoff_summary(
        verdict=verdict,
        contacts=contacts,
        agency_name=agency_name,
        country=country,
    )
    return summary.model_dump(mode="json")
