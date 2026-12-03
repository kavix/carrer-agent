"""Deterministic agency verification, clone detection, and license validity tools."""

import re
from datetime import date
from typing import Optional

from rapidfuzz import fuzz

from carrer_agent.models.schemas import (
    AgencyLookupResult,
    AgencyRecord,
    AgencyStatus,
    LicenseStatusResult,
)
from carrer_agent.repositories.base import SafeMigrateRepository

_SUFFIX_PATTERN = re.compile(
    r"\b("
    r"pvt|ltd|limited|private|foreign|employment|agency|services|overseas|"
    r"manpower|recruiters|recruitment|travels|travel|tours|enterprises|"
    r"international|holdings|group|co|company|"
    r"widesha|videsha|rakiya|sewa|ayathanaya"
    r")\b",
    re.IGNORECASE,
)


def normalize_agency_name(name: str) -> str:
    """Normalize an agency name for cross-script and spelling-variant matching.

    Args:
        name: Raw agency name in English, Sinhala, Tamil, or Romanized form.

    Returns:
        Lowercased, punctuation-free string with common corporate suffixes removed.
    """
    cleaned = re.sub(r"[^\w\s\u0D80-\u0DFF\u0B80-\u0BFF]", " ", name)
    cleaned = _SUFFIX_PATTERN.sub(" ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip().lower()


def normalize_lk_phone(phone: str) -> str:
    """Normalize a Sri Lankan phone number to +94XXXXXXXXX format when possible.

    Args:
        phone: Raw phone string (e.g., '011-234 5678', '94771234567', '+94 77 123 4567').

    Returns:
        Normalized phone digits prefixed with '+94' for local/94 numbers.
    """
    digits = re.sub(r"\D", "", phone)
    if not digits:
        return ""
    if digits.startswith("0") and len(digits) == 10:
        return f"+94{digits[1:]}"
    if digits.startswith("94") and len(digits) == 11:
        return f"+{digits}"
    if len(digits) == 9:
        return f"+94{digits}"
    return f"+{digits}"


def _find_owner_overlap(
    repository: SafeMigrateRepository,
    agency: AgencyRecord,
) -> Optional[str]:
    """Check if any current owner was linked to a previously cancelled agency."""
    current_owners = {o.strip().lower() for o in agency.owners}
    for event in repository.list_owner_events():
        if (
            event.event_type == "cancelled"
            and event.agency_id != agency.id
            and event.owner_name.strip().lower() in current_owners
        ):
            return (
                f"Owner '{event.owner_name}' is linked to cancelled agency "
                f"'{event.agency_name}' ({event.event_date.isoformat()})."
            )
    return None


def lookup_agency(
    repository: SafeMigrateRepository,
    name: Optional[str] = None,
    phone: Optional[str] = None,
    address: Optional[str] = None,
) -> AgencyLookupResult:
    """Verify an agency against SLBFE records using fuzzy name and phone matching.

    Detects:
    - Exact or fuzzy name/alias matches (including Sinhala/Tamil/misspelled variants)
    - Clone agencies (name matches an official agency, but phone does not)
    - Owner overlap with previously cancelled agencies

    Args:
        repository: Data repository containing SLBFE agency records.
        name: Agency name provided by the worker or extracted from an ad.
        phone: Agency phone number provided by the worker or ad.
        address: Optional agency address.

    Returns:
        AgencyLookupResult with match status, official record details, and warnings.
    """
    _ = address  # Reserved for future address-similarity scoring.
    agencies = repository.list_agencies()
    norm_phone = normalize_lk_phone(phone) if phone else ""

    best_agency: Optional[AgencyRecord] = None
    best_score = 0.0

    if name and name.strip():
        query = normalize_agency_name(name)
        for agency in agencies:
            candidates = [agency.name, *agency.aliases]
            for candidate in candidates:
                # Compare both raw lowercase and suffix-stripped normalized forms.
                raw_score = fuzz.WRatio(name.strip().lower(), candidate.strip().lower())
                norm_candidate = normalize_agency_name(candidate)
                norm_score = (
                    fuzz.WRatio(query, norm_candidate) if query and norm_candidate else 0.0
                )
                score = max(raw_score, norm_score)
                if score > best_score:
                    best_score = score
                    best_agency = agency

    # If no name matched strongly, try direct phone lookup.
    if (best_agency is None or best_score < 70.0) and norm_phone:
        for agency in agencies:
            official_phones = {normalize_lk_phone(p) for p in agency.phones}
            if norm_phone in official_phones:
                best_agency = agency
                best_score = 100.0
                break

    if best_agency is None or best_score < 70.0:
        return AgencyLookupResult(match_status="not_found", match_score=best_score)

    official_phones = {normalize_lk_phone(p) for p in best_agency.phones}
    phone_mismatch = bool(norm_phone and official_phones and norm_phone not in official_phones)

    if phone_mismatch:
        match_status = "clone_suspected"
    elif best_score >= 95.0:
        match_status = "exact"
    else:
        match_status = "fuzzy"

    owner_warning = _find_owner_overlap(repository, best_agency)

    return AgencyLookupResult(
        match_status=match_status,
        agency_id=best_agency.id,
        official_name=best_agency.name,
        license_no=best_agency.license_no,
        status=best_agency.status,
        official_phones=best_agency.phones,
        official_address=best_agency.address,
        match_score=round(best_score, 2),
        phone_mismatch=phone_mismatch,
        owner_overlap_warning=owner_warning,
        source_url=best_agency.source_url,
        last_updated=best_agency.last_updated,
    )


def check_license_validity(
    repository: SafeMigrateRepository,
    agency_id: str,
    reference_date: Optional[date] = None,
) -> Optional[LicenseStatusResult]:
    """Check whether a matched agency's SLBFE license is active, expired, or suspended.

    Args:
        repository: Data repository containing SLBFE agency records.
        agency_id: Unique ID of the matched agency.
        reference_date: Optional date override for deterministic testing.

    Returns:
        LicenseStatusResult, or None if the agency_id does not exist.
    """
    agency = repository.get_agency_by_id(agency_id)
    if agency is None:
        return None

    today = reference_date or date.today()
    days_remaining = (agency.expires_on - today).days

    effective_status: AgencyStatus = agency.status
    if effective_status == "active" and days_remaining < 0:
        effective_status = "expired"

    return LicenseStatusResult(
        agency_id=agency.id,
        status=effective_status,
        issued_on=agency.issued_on,
        expires_on=agency.expires_on,
        days_until_expiry=days_remaining,
        source_url=agency.source_url,
        last_updated=agency.last_updated,
    )
