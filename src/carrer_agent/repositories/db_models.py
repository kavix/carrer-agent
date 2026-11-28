"""SQLAlchemy ORM models for SafeMigrate (SQLite & Postgres/Supabase compatible)."""

from datetime import date, datetime, timezone
from typing import Optional

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    """Declarative base for SafeMigrate tables."""


class AgencyRow(Base):
    """SLBFE licensed, expired, suspended, or cancelled agency record."""

    __tablename__ = "agencies"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(255), index=True)
    aliases: Mapped[list[str]] = mapped_column(JSON, default=list)
    license_no: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(32), index=True)
    issued_on: Mapped[date] = mapped_column(Date)
    expires_on: Mapped[date] = mapped_column(Date)
    address: Mapped[str] = mapped_column(Text)
    district: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    phones: Mapped[list[str]] = mapped_column(JSON, default=list)
    email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    owners: Mapped[list[str]] = mapped_column(JSON, default=list)
    countries_recruiting: Mapped[list[str]] = mapped_column(JSON, default=list)
    source_url: Mapped[str] = mapped_column(Text)
    last_updated: Mapped[date] = mapped_column(Date)


class AgencyOwnerEventRow(Base):
    """Historical owner/license events for detecting re-registered cancelled owners."""

    __tablename__ = "agency_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    agency_id: Mapped[str] = mapped_column(String(64), index=True)
    agency_name: Mapped[str] = mapped_column(String(255))
    owner_name: Mapped[str] = mapped_column(String(255), index=True)
    event_type: Mapped[str] = mapped_column(String(32))
    event_date: Mapped[date] = mapped_column(Date)
    source_url: Mapped[str] = mapped_column(Text)


class JobOrderRow(Base):
    """Approved SLBFE foreign job order."""

    __tablename__ = "job_orders"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    agency_id: Mapped[str] = mapped_column(String(64), index=True)
    foreign_employer: Mapped[str] = mapped_column(String(255))
    country: Mapped[str] = mapped_column(String(128), index=True)
    job_category: Mapped[str] = mapped_column(String(128), index=True)
    positions: Mapped[int] = mapped_column(Integer)
    remaining_vacancies: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    min_salary: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    min_salary_amount: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    min_salary_currency: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    facilities: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    max_chargeable_fee_lkr: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    approved_on: Mapped[date] = mapped_column(Date)
    source_url: Mapped[str] = mapped_column(Text)
    last_updated: Mapped[date] = mapped_column(Date)


class FeeLimitRow(Base):
    """Published SLBFE maximum recruitment fee."""

    __tablename__ = "fee_limits"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    country: Mapped[str] = mapped_column(String(128), index=True)
    job_category: Mapped[str] = mapped_column(String(128), index=True)
    max_fee_lkr: Mapped[float] = mapped_column(Float)
    effective_date: Mapped[date] = mapped_column(Date)
    source_url: Mapped[str] = mapped_column(Text)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class CountryContractRuleRow(Base):
    """Destination-specific employment contract rule."""

    __tablename__ = "rules"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    country: Mapped[str] = mapped_column(String(128), index=True)
    rule_type: Mapped[str] = mapped_column(String(64))
    description: Mapped[str] = mapped_column(Text)
    min_salary_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    max_daily_hours: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    source_url: Mapped[str] = mapped_column(Text)


class OfficialContactRow(Base):
    """Verified government body or embassy escalation contact."""

    __tablename__ = "contacts"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    body: Mapped[str] = mapped_column(String(255))
    purpose: Mapped[str] = mapped_column(Text)
    situations: Mapped[list[str]] = mapped_column(JSON, default=list)
    country: Mapped[Optional[str]] = mapped_column(String(128), nullable=True, index=True)
    phone: Mapped[str] = mapped_column(String(128))
    url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    language_support: Mapped[list[str]] = mapped_column(JSON, default=list)


class CheckAuditRow(Base):
    """Privacy-safe check audit record (never stores personal identity or documents)."""

    __tablename__ = "checks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    channel: Mapped[str] = mapped_column(String(32), default="web")
    language: Mapped[str] = mapped_column(String(8), default="en")
    input_type: Mapped[str] = mapped_column(String(32), default="text")
    verdict: Mapped[str] = mapped_column(String(64), index=True)
    score: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )

    findings: Mapped[list["CheckFindingRow"]] = relationship(
        back_populates="check", cascade="all, delete-orphan"
    )


class CheckFindingRow(Base):
    """Individual finding linked to an anonymized check record."""

    __tablename__ = "check_findings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    check_id: Mapped[int] = mapped_column(ForeignKey("checks.id", ondelete="CASCADE"), index=True)
    checker: Mapped[str] = mapped_column(String(64))
    label: Mapped[str] = mapped_column(String(128))
    severity: Mapped[str] = mapped_column(String(32))
    evidence_text: Mapped[str] = mapped_column(Text)
    source_url: Mapped[str] = mapped_column(Text)

    check: Mapped[CheckAuditRow] = relationship(back_populates="findings")


class FeedbackRow(Base):
    """Worker feedback on report clarity and helpfulness."""

    __tablename__ = "feedback"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    check_id: Mapped[int] = mapped_column(ForeignKey("checks.id", ondelete="CASCADE"), index=True)
    helpful: Mapped[bool] = mapped_column(Boolean)
    comment: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
