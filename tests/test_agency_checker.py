"""Tests for agency fuzzy matching, clone detection, owner overlap, and license validity."""

from datetime import date

from carrer_agent.repositories import InMemorySafeMigrateRepository
from carrer_agent.tools.agency import (
    check_license_validity,
    lookup_agency,
    normalize_lk_phone,
)


def test_normalize_lk_phone() -> None:
    """Sri Lankan local and international phone formats normalize consistently."""
    assert normalize_lk_phone("011-234 5678") == "+94112345678"
    assert normalize_lk_phone("94771234567") == "+94771234567"
    assert normalize_lk_phone("+94 77 123 4567") == "+94771234567"


def test_lookup_agency_fuzzy_and_sinhala_alias() -> None:
    """Misspelled English and Sinhala aliases match the official agency."""
    repo = InMemorySafeMigrateRepository()

    misspelled = lookup_agency(repo, name="Lanka Horizen Agency", phone="0112345678")
    assert misspelled.agency_id == "ag-001"
    assert misspelled.phone_mismatch is False

    sinhala = lookup_agency(repo, name="ලංකා හොරයිසන්")
    assert sinhala.agency_id == "ag-001"

    transliterated = lookup_agency(repo, name="lanka horizen widesha rakiya")
    assert transliterated.agency_id == "ag-001"


def test_lookup_agency_detects_clone_phone_mismatch() -> None:
    """Matching name with an unrecognized phone flags a suspected clone."""
    repo = InMemorySafeMigrateRepository()
    res = lookup_agency(repo, name="Lanka Horizon", phone="0779999999")
    assert res.match_status == "clone_suspected"
    assert res.phone_mismatch is True


def test_lookup_agency_detects_cancelled_owner_overlap() -> None:
    """Active agency whose owner ran a cancelled agency surfaces a warning."""
    repo = InMemorySafeMigrateRepository()
    res = lookup_agency(repo, name="New Dawn Global Recruiters")
    assert res.agency_id == "ag-005"
    assert res.owner_overlap_warning is not None
    assert "Golden Gate" in res.owner_overlap_warning


def test_check_license_validity_detects_expired_and_suspended() -> None:
    """License validity reflects expired dates and suspended statuses."""
    repo = InMemorySafeMigrateRepository()
    ref = date(2026, 11, 28)

    active = check_license_validity(repo, "ag-001", reference_date=ref)
    assert active is not None and active.status == "active"

    expired = check_license_validity(repo, "ag-003", reference_date=ref)
    assert expired is not None and expired.status == "expired"

    suspended = check_license_validity(repo, "ag-004", reference_date=ref)
    assert suspended is not None and suspended.status == "suspended"
