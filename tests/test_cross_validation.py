"""Tests for cross-agent validation against SLBFE job orders and citations."""

from datetime import date

from carrer_agent.models.schemas import ContractExtractionResult, JobOrderRecord
from carrer_agent.tools.contract import cross_check_consistency


def test_cross_check_consistency_flags_salary_fee_and_filled_vacancies() -> None:
    """Cross-validator catches salary below SLBFE minimum, overcharge, and 0 vacancies."""
    job_order = JobOrderRecord(
        id="slbfe-jo-test",
        agency_id="slbfe-0670",
        foreign_employer="0670 - ASIALINK INTERNATIONAL (PVT) LTD",
        country="UAE",
        job_category="Waiter - General",
        positions=20,
        remaining_vacancies=0,
        min_salary="AED 1500",
        min_salary_amount=1500.0,
        min_salary_currency="AED",
        facilities="Food, Accommodation, Air Ticket",
        max_chargeable_fee_lkr=95000.0,
        approved_on=date(2026, 11, 20),
        source_url="https://applications.slbfe.lk/feb/feo/actjobsjsearchdisplay.asp",
        last_updated=date(2026, 11, 28),
    )
    contract = ContractExtractionResult(
        country="UAE",
        job_title="Waiter",
        monthly_salary=1100.0,
    )
    findings = cross_check_consistency(
        contract=contract,
        job_order=job_order,
        demanded_fee_lkr=180000.0,
    )
    labels = {f.label for f in findings}
    assert "job_order_vacancies_filled" in labels
    assert "fee_exceeds_job_order_maximum" in labels
    assert "salary_below_slbfe_minimum" in labels
    assert all(bool(f.source_url) for f in findings)
