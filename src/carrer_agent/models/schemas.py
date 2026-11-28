"""Pydantic data models for SafeMigrate."""

from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, Field

LanguageCode = Literal["si", "ta", "en"]
ConfidenceLevel = Literal["high", "low", "missing"]
SeverityLevel = Literal["info", "warning", "high", "critical"]
AgencyStatus = Literal["active", "expired", "suspended", "cancelled"]
VerdictLabel = Literal[
    "No red flags found",
    "Check these points",
    "High risk, do not pay or sign",
    "Could not verify",
]


class AgencyRecord(BaseModel):
    """Official SLBFE recruitment agency record."""

    id: str
    name: str
    aliases: list[str] = Field(default_factory=list)
    license_no: str
    status: AgencyStatus
    issued_on: date
    expires_on: date
    address: str
    district: Optional[str] = None
    phones: list[str] = Field(default_factory=list)
    email: Optional[str] = None
    owners: list[str] = Field(default_factory=list)
    countries_recruiting: list[str] = Field(default_factory=list)
    source_url: str
    last_updated: date


class AgencyOwnerEvent(BaseModel):
    """Historical owner or license event (e.g., cancelled or suspended)."""

    agency_id: str
    agency_name: str
    owner_name: str
    event_type: Literal["suspended", "cancelled", "renewed"]
    event_date: date
    source_url: str


class JobOrderRecord(BaseModel):
    """Approved SLBFE foreign job order."""

    id: str
    agency_id: str
    foreign_employer: str
    country: str
    job_category: str
    positions: int
    remaining_vacancies: Optional[int] = None
    min_salary: Optional[str] = None
    min_salary_amount: Optional[float] = None
    min_salary_currency: Optional[str] = None
    facilities: Optional[str] = None
    max_chargeable_fee_lkr: Optional[float] = None
    approved_on: date
    source_url: str
    last_updated: date


class FeeLimitRecord(BaseModel):
    """Published maximum recruitment fee for a destination and job category."""

    country: str
    job_category: str
    max_fee_lkr: float
    effective_date: date
    source_url: str
    note: Optional[str] = None


class CountryContractRule(BaseModel):
    """Destination-specific contract rule."""

    id: str
    country: str
    rule_type: str
    description: str
    min_salary_usd: Optional[float] = None
    max_daily_hours: Optional[float] = None
    source_url: str


class OfficialContact(BaseModel):
    """Verified official body or embassy contact for escalation."""

    id: str
    body: str
    purpose: str
    situations: list[str] = Field(default_factory=list)
    country: Optional[str] = None
    phone: str
    url: Optional[str] = None
    language_support: list[LanguageCode] = Field(default_factory=lambda: ["si", "ta", "en"])


class Finding(BaseModel):
    """Single evidence-backed finding produced by a deterministic checker."""

    checker: str
    label: str
    severity: SeverityLevel
    points: int = 0
    evidence_text: str
    source_url: str
    source_date: Optional[str] = None


class EmergencyCheckResult(BaseModel):
    """Result of the fast safety pre-router."""

    is_emergency: bool
    situation_type: Optional[str] = None
    matched_signals: list[str] = Field(default_factory=list)


class AgencyLookupResult(BaseModel):
    """Result of fuzzy and phone-based agency verification."""

    match_status: Literal["exact", "fuzzy", "clone_suspected", "not_found"]
    agency_id: Optional[str] = None
    official_name: Optional[str] = None
    license_no: Optional[str] = None
    status: Optional[AgencyStatus] = None
    official_phones: list[str] = Field(default_factory=list)
    official_address: Optional[str] = None
    match_score: float = 0.0
    phone_mismatch: bool = False
    owner_overlap_warning: Optional[str] = None
    source_url: Optional[str] = None
    last_updated: Optional[date] = None


class LicenseStatusResult(BaseModel):
    """Result of checking an agency's license validity."""

    agency_id: str
    status: AgencyStatus
    issued_on: date
    expires_on: date
    days_until_expiry: int
    source_url: str
    last_updated: date


class VacancyLookupResult(BaseModel):
    """Result of checking whether a vacancy matches an approved job order."""

    found: bool
    matched_job_orders: list[JobOrderRecord] = Field(default_factory=list)
    source_url: Optional[str] = None
    last_updated: Optional[date] = None


class FeeCheckResult(BaseModel):
    """Result of comparing a demanded fee against the published SLBFE limit."""

    status: Literal["within_limit", "above_limit", "could_not_verify"]
    max_fee_lkr: Optional[float] = None
    demanded_lkr: float
    difference_lkr: Optional[float] = None
    effective_date: Optional[date] = None
    outdated_warning: bool = False
    source_url: Optional[str] = None


class AdExtractionResult(BaseModel):
    """Structured fields extracted from a job advertisement screenshot or text."""

    agency_name: Optional[str] = None
    license_no: Optional[str] = None
    phone_numbers: list[str] = Field(default_factory=list)
    country: Optional[str] = None
    job_title: Optional[str] = None
    advertised_salary: Optional[float] = None
    currency: Optional[str] = None
    fee_mentioned_lkr: Optional[float] = None
    raw_text: str = ""
    confidence: dict[str, ConfidenceLevel] = Field(default_factory=dict)


class ContractExtractionResult(BaseModel):
    """Structured fields extracted from one or more contract photos."""

    employer_name: Optional[str] = None
    country: Optional[str] = None
    job_title: Optional[str] = None
    monthly_salary: Optional[float] = None
    currency: Optional[str] = None
    working_hours_per_day: Optional[float] = None
    contract_duration_months: Optional[int] = None
    housing_provided: Optional[bool] = None
    return_ticket_provided: Optional[bool] = None
    salary_deductions: Optional[str] = None
    passport_retention_clause: Optional[bool] = None
    unreadable_pages: list[int] = Field(default_factory=list)
    confidence: dict[str, ConfidenceLevel] = Field(default_factory=dict)


class RiskVerdict(BaseModel):
    """Final deterministic verdict computed from all findings."""

    verdict: VerdictLabel
    score: int
    critical_override: bool = False
    missing_key_data: bool = False
    findings: list[Finding] = Field(default_factory=list)


class HandoffSummary(BaseModel):
    """Privacy-safe summary for SLBFE 1989 or NGO escalation."""

    verdict: VerdictLabel
    score: int
    agency_name: Optional[str] = None
    country: Optional[str] = None
    key_red_flags: list[str] = Field(default_factory=list)
    recommended_contacts: list[OfficialContact] = Field(default_factory=list)
    summary_text: str
