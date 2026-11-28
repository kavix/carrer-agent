"""Deterministic contract rule checking and ad-vs-contract cross-checking."""

from typing import Optional

from rapidfuzz import fuzz

from carrer_agent.models.schemas import (
    AdExtractionResult,
    AgencyLookupResult,
    ContractExtractionResult,
    Finding,
    JobOrderRecord,
)
from carrer_agent.repositories.base import SafeMigrateRepository


def apply_contract_rules(
    repository: SafeMigrateRepository,
    fields: ContractExtractionResult,
    country: Optional[str] = None,
) -> tuple[list[Finding], bool]:
    """Evaluate extracted contract terms against country labour rules.

    Args:
        repository: Data repository containing destination contract rules.
        fields: Structured contract fields extracted from photos.
        country: Destination country (falls back to fields.country if omitted).

    Returns:
        Tuple of (list of Finding objects, missing_key_data flag).
    """
    findings: list[Finding] = []
    missing_key_data = False
    target_country = country or fields.country

    if fields.unreadable_pages:
        missing_key_data = True
        pages = ", ".join(str(p) for p in fields.unreadable_pages)
        findings.append(
            Finding(
                checker="contract_rules",
                label="unreadable_contract_pages",
                severity="warning",
                points=0,
                evidence_text=f"Contract page(s) {pages} could not be read clearly; please resend clearer photos.",
                source_url="https://www.slbfe.lk/",
            )
        )

    if fields.monthly_salary is None:
        missing_key_data = True
        findings.append(
            Finding(
                checker="contract_rules",
                label="salary_missing",
                severity="high",
                points=25,
                evidence_text="Monthly salary is missing or unreadable in the contract.",
                source_url="https://www.slbfe.lk/",
            )
        )

    if fields.passport_retention_clause is True:
        findings.append(
            Finding(
                checker="contract_rules",
                label="passport_holding_clause",
                severity="critical",
                points=40,
                evidence_text="Contract contains a clause allowing the employer/agent to hold the worker's passport.",
                source_url="https://www.slbfe.lk/complaint-management/",
            )
        )

    if fields.salary_deductions and any(
        kw in fields.salary_deductions.lower()
        for kw in ("recruitment fee", "visa cost", "debt", "agency fee")
    ):
        findings.append(
            Finding(
                checker="contract_rules",
                label="illegal_salary_deduction",
                severity="high",
                points=25,
                evidence_text=f"Contract lists questionable salary deductions: {fields.salary_deductions}",
                source_url="https://www.slbfe.lk/",
            )
        )

    if target_country:
        rules = repository.list_contract_rules(target_country)
        for rule in rules:
            if (
                rule.max_daily_hours is not None
                and fields.working_hours_per_day is not None
                and fields.working_hours_per_day > rule.max_daily_hours
            ):
                findings.append(
                    Finding(
                        checker="contract_rules",
                        label="excessive_working_hours",
                        severity="warning",
                        points=15,
                        evidence_text=(
                            f"Contract specifies {fields.working_hours_per_day} hours/day, "
                            f"exceeding standard {rule.max_daily_hours} hours/day in {target_country}."
                        ),
                        source_url=rule.source_url,
                    )
                )

    return findings, missing_key_data


def cross_check_consistency(
    agency: Optional[AgencyLookupResult] = None,
    ad: Optional[AdExtractionResult] = None,
    contract: Optional[ContractExtractionResult] = None,
    job_order: Optional[JobOrderRecord] = None,
    demanded_fee_lkr: Optional[float] = None,
) -> list[Finding]:
    """Compare ad, contract, SLBFE job order, and agency records for mismatches.

    Args:
        agency: Optional agency verification result.
        ad: Optional extracted job ad fields.
        contract: Optional extracted contract fields.
        job_order: Optional matched SLBFE JobOrderRecord.
        demanded_fee_lkr: Optional recruitment fee demanded from the worker.

    Returns:
        List of Finding objects describing any cross-document discrepancies.
    """
    findings: list[Finding] = []

    if ad and contract:
        if ad.job_title and contract.job_title:
            job_sim = fuzz.WRatio(ad.job_title.lower(), contract.job_title.lower())
            if job_sim < 65:
                findings.append(
                    Finding(
                        checker="cross_checker",
                        label="ad_contract_job_mismatch",
                        severity="high",
                        points=30,
                        evidence_text=(
                            f"Ad promises '{ad.job_title}' but contract states '{contract.job_title}'."
                        ),
                        source_url="https://www.slbfe.lk/complaint-management/",
                    )
                )

        if (
            ad.advertised_salary is not None
            and contract.monthly_salary is not None
            and contract.monthly_salary < ad.advertised_salary * 0.85
        ):
            findings.append(
                Finding(
                    checker="cross_checker",
                    label="ad_contract_salary_mismatch",
                    severity="high",
                    points=30,
                    evidence_text=(
                        f"Ad salary ({ad.advertised_salary}) is significantly higher than "
                        f"contract salary ({contract.monthly_salary})."
                    ),
                    source_url="https://www.slbfe.lk/complaint-management/",
                )
            )

    if agency and agency.phone_mismatch:
        findings.append(
            Finding(
                checker="cross_checker",
                label="clone_agency_phone_mismatch",
                severity="critical",
                points=50,
                evidence_text=(
                    f"Name resembles '{agency.official_name}' but phone number does not match "
                    f"official SLBFE numbers ({', '.join(agency.official_phones)})."
                ),
                source_url=agency.source_url or "https://www.slbfe.lk/",
                source_date=agency.last_updated.isoformat() if agency.last_updated else None,
            )
        )

    if job_order is not None:
        if job_order.remaining_vacancies is not None and job_order.remaining_vacancies <= 0:
            findings.append(
                Finding(
                    checker="cross_checker",
                    label="job_order_vacancies_filled",
                    severity="warning",
                    points=20,
                    evidence_text="SLBFE shows 0 remaining unfilled vacancies for this job order.",
                    source_url=job_order.source_url,
                    source_date=job_order.last_updated.isoformat(),
                )
            )
        if (
            demanded_fee_lkr is not None
            and job_order.max_chargeable_fee_lkr is not None
            and demanded_fee_lkr > job_order.max_chargeable_fee_lkr
        ):
            findings.append(
                Finding(
                    checker="cross_checker",
                    label="fee_exceeds_job_order_maximum",
                    severity="high",
                    points=30,
                    evidence_text=(
                        f"Demanded fee ({demanded_fee_lkr:,.0f} LKR) exceeds SLBFE job-order "
                        f"Maximum Chargable Amount ({job_order.max_chargeable_fee_lkr:,.0f} LKR)."
                    ),
                    source_url=job_order.source_url,
                    source_date=job_order.last_updated.isoformat(),
                )
            )
        offered_salary = (
            contract.monthly_salary
            if contract and contract.monthly_salary is not None
            else (ad.advertised_salary if ad else None)
        )
        if (
            offered_salary is not None
            and job_order.min_salary_amount is not None
            and offered_salary < job_order.min_salary_amount
        ):
            findings.append(
                Finding(
                    checker="cross_checker",
                    label="salary_below_slbfe_minimum",
                    severity="high",
                    points=30,
                    evidence_text=(
                        f"Offered salary ({offered_salary}) is below SLBFE Minimum Salary "
                        f"({job_order.min_salary or job_order.min_salary_amount})."
                    ),
                    source_url=job_order.source_url,
                    source_date=job_order.last_updated.isoformat(),
                )
            )

    return findings
