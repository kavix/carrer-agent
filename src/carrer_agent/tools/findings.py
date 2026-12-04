"""Shared deterministic Finding builders used by both REST services and ADK tools."""

from typing import Optional

from carrer_agent.models.schemas import (
    AgencyLookupResult,
    FeeCheckResult,
    Finding,
    LicenseStatusResult,
    VacancyLookupResult,
)
from carrer_agent.repositories.seed_data import (
    SLBFE_AGENCY_SOURCE,
    SLBFE_CHARTER_SOURCE,
)


def build_agency_findings(
    res: AgencyLookupResult,
    queried_label: Optional[str] = None,
) -> list[Finding]:
    """Build deterministic Findings from an AgencyLookupResult."""
    findings: list[Finding] = []
    source_date = res.last_updated.isoformat() if res.last_updated else None
    source_url = res.source_url or SLBFE_AGENCY_SOURCE

    if res.match_status == "not_found":
        target = f"'{queried_label}'" if queried_label else "the provided agency"
        findings.append(
            Finding(
                checker="agency",
                label="agency_not_found",
                severity="high",
                points=40,
                evidence_text=f"Agency {target} was not found on the official SLBFE list.",
                source_url=SLBFE_AGENCY_SOURCE,
            )
        )
        return findings

    if res.phone_mismatch:
        phones = ", ".join(res.official_phones) or "N/A"
        findings.append(
            Finding(
                checker="agency",
                label="clone_agency_phone_mismatch",
                severity="critical",
                points=50,
                evidence_text=(
                    f"Name resembles '{res.official_name}' ({res.license_no}), "
                    f"but the phone number does not match official SLBFE records ({phones})."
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
    return findings


def build_license_findings(lic: Optional[LicenseStatusResult]) -> list[Finding]:
    """Build deterministic Findings from a LicenseStatusResult."""
    if lic is None:
        return []
    findings: list[Finding] = []
    source_date = lic.last_updated.isoformat()
    if lic.status in ("suspended", "cancelled"):
        findings.append(
            Finding(
                checker="license",
                label="agency_suspended_or_cancelled",
                severity="critical",
                points=60,
                evidence_text=f"License status is {lic.status} (expired/updated {lic.expires_on}).",
                source_url=lic.source_url,
                source_date=source_date,
            )
        )
    elif lic.status == "expired":
        findings.append(
            Finding(
                checker="license",
                label="agency_license_expired",
                severity="high",
                points=30,
                evidence_text=f"License expired on {lic.expires_on.isoformat()}.",
                source_url=lic.source_url,
                source_date=source_date,
            )
        )
    return findings


def build_vacancy_findings(
    vac: VacancyLookupResult,
    country: str,
    job_title: str,
) -> list[Finding]:
    """Build deterministic Findings from a VacancyLookupResult."""
    if vac.found:
        return []
    return [
        Finding(
            checker="vacancy",
            label="vacancy_not_found",
            severity="warning",
            points=25,
            evidence_text=f"No approved SLBFE job order found for '{job_title}' in {country}.",
            source_url=SLBFE_AGENCY_SOURCE,
        )
    ]


def build_fee_findings(fee: FeeCheckResult, amount_lkr: float) -> list[Finding]:
    """Build deterministic Findings from a FeeCheckResult."""
    if fee.status != "above_limit":
        return []
    return [
        Finding(
            checker="fee",
            label="fee_above_limit",
            severity="high",
            points=30,
            evidence_text=(
                f"Demanded fee ({amount_lkr:,.0f} LKR) exceeds published maximum "
                f"({fee.max_fee_lkr:,.0f} LKR, effective {fee.effective_date})."
            ),
            source_url=fee.source_url or SLBFE_CHARTER_SOURCE,
            source_date=fee.effective_date.isoformat() if fee.effective_date else None,
        )
    ]
