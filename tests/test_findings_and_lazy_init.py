"""Tests for shared Finding builders and lazy repository/A2A initialization."""

from datetime import date

from carrer_agent.models.schemas import (
    AgencyLookupResult,
    FeeCheckResult,
    LicenseStatusResult,
    VacancyLookupResult,
)
from carrer_agent.repositories.seed_data import SLBFE_AGENCY_SOURCE
from carrer_agent.tools.findings import (
    build_agency_findings,
    build_fee_findings,
    build_license_findings,
    build_vacancy_findings,
)


def test_shared_finding_builders_produce_cited_findings() -> None:
    """Shared builders produce deterministic findings with source_url citations."""
    not_found = build_agency_findings(AgencyLookupResult(match_status="not_found"), "TestCo")
    assert len(not_found) == 1
    assert not_found[0].label == "agency_not_found"
    assert not_found[0].source_url == SLBFE_AGENCY_SOURCE

    lic = build_license_findings(
        LicenseStatusResult(
            agency_id="a1",
            license_no="123",
            status="expired",
            issued_on=date(2023, 1, 1),
            expires_on=date(2024, 1, 1),
            days_until_expiry=-100,
            source_url=SLBFE_AGENCY_SOURCE,
            last_updated=date(2025, 1, 1),
        )
    )
    assert len(lic) == 1
    assert lic[0].label == "agency_license_expired"

    vac = build_vacancy_findings(VacancyLookupResult(found=False), "UAE", "Waiter")
    assert len(vac) == 1
    assert vac[0].label == "vacancy_not_found"

    fee = build_fee_findings(
        FeeCheckResult(
            status="above_limit",
            demanded_lkr=200000.0,
            max_fee_lkr=95000.0,
            effective_date=date(2025, 1, 1),
        ),
        amount_lkr=200000.0,
    )
    assert len(fee) == 1
    assert fee[0].label == "fee_above_limit"


def test_a2a_server_lazy_factories_and_aliases() -> None:
    """a2a_server exposes lazy factories and backwards-compatible ASGI aliases."""
    from carrer_agent import a2a_server

    app1 = a2a_server.create_safemigrate_a2a_app()
    assert a2a_server.safemigrate_a2a_app is app1
    app2 = a2a_server.create_agency_a2a_app()
    assert a2a_server.agency_a2a_app is app2
