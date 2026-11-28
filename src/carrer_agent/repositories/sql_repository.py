"""SQLAlchemy repository implementation for SafeMigrate."""

from typing import Any, Optional

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from carrer_agent.models.schemas import (
    AgencyOwnerEvent,
    AgencyRecord,
    CountryContractRule,
    FeeLimitRecord,
    JobOrderRecord,
    OfficialContact,
    RiskVerdict,
)
from carrer_agent.repositories.base import SafeMigrateRepository
from carrer_agent.repositories.db_models import (
    AgencyOwnerEventRow,
    AgencyRow,
    Base,
    CheckAuditRow,
    CheckFindingRow,
    CountryContractRuleRow,
    FeeLimitRow,
    FeedbackRow,
    JobOrderRow,
    OfficialContactRow,
)
from carrer_agent.repositories.seed_data import (
    SEED_AGENCIES,
    SEED_CONTACTS,
    SEED_CONTRACT_RULES,
    SEED_FEE_LIMITS,
    SEED_JOB_ORDERS,
    SEED_OWNER_EVENTS,
)


class SqlSafeMigrateRepository(SafeMigrateRepository):
    """Database-backed repository supporting SQLite (local) and Postgres/Supabase."""

    def __init__(self, database_url: str = "sqlite:///./safemigrate.db") -> None:
        connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
        self.engine = create_engine(database_url, connect_args=connect_args, future=True)
        self._session_factory = sessionmaker(bind=self.engine, expire_on_commit=False)

    def create_tables(self) -> None:
        """Create all SafeMigrate database tables if they do not exist."""
        Base.metadata.create_all(self.engine)

    def seed_if_empty(self) -> None:
        """Populate initial SLBFE seed records and ensure all SEED_CONTACTS exist."""
        with self._session_factory() as session:
            existing_contact_ids = set(session.scalars(select(OfficialContactRow.id)).all())
            missing_contacts = [
                OfficialContactRow(
                    id=c.id,
                    body=c.body,
                    purpose=c.purpose,
                    situations=c.situations,
                    country=c.country,
                    phone=c.phone,
                    url=c.url,
                    language_support=list(c.language_support),
                )
                for c in SEED_CONTACTS
                if c.id not in existing_contact_ids
            ]
            if missing_contacts:
                session.add_all(missing_contacts)
                session.commit()

            count = session.scalar(select(func.count()).select_from(AgencyRow)) or 0
            if count > 0:
                return

            session.add_all(
                [
                    AgencyRow(
                        id=a.id,
                        name=a.name,
                        aliases=a.aliases,
                        license_no=a.license_no,
                        status=a.status,
                        issued_on=a.issued_on,
                        expires_on=a.expires_on,
                        address=a.address,
                        phones=a.phones,
                        email=a.email,
                        owners=a.owners,
                        source_url=a.source_url,
                        last_updated=a.last_updated,
                    )
                    for a in SEED_AGENCIES
                ]
            )
            session.add_all(
                [
                    AgencyOwnerEventRow(
                        agency_id=e.agency_id,
                        agency_name=e.agency_name,
                        owner_name=e.owner_name,
                        event_type=e.event_type,
                        event_date=e.event_date,
                        source_url=e.source_url,
                    )
                    for e in SEED_OWNER_EVENTS
                ]
            )
            session.add_all(
                [
                    JobOrderRow(
                        id=j.id,
                        agency_id=j.agency_id,
                        foreign_employer=j.foreign_employer,
                        country=j.country,
                        job_category=j.job_category,
                        positions=j.positions,
                        approved_on=j.approved_on,
                        source_url=j.source_url,
                        last_updated=j.last_updated,
                    )
                    for j in SEED_JOB_ORDERS
                ]
            )
            session.add_all(
                [
                    FeeLimitRow(
                        country=f.country,
                        job_category=f.job_category,
                        max_fee_lkr=f.max_fee_lkr,
                        effective_date=f.effective_date,
                        source_url=f.source_url,
                        note=f.note,
                    )
                    for f in SEED_FEE_LIMITS
                ]
            )
            session.add_all(
                [
                    CountryContractRuleRow(
                        id=r.id,
                        country=r.country,
                        rule_type=r.rule_type,
                        description=r.description,
                        min_salary_usd=r.min_salary_usd,
                        max_daily_hours=r.max_daily_hours,
                        source_url=r.source_url,
                    )
                    for r in SEED_CONTRACT_RULES
                ]
            )
            session.commit()

    def _to_agency(self, row: AgencyRow) -> AgencyRecord:
        return AgencyRecord(
            id=row.id,
            name=row.name,
            aliases=list(row.aliases or []),
            license_no=row.license_no,
            status=row.status,  # type: ignore[arg-type]
            issued_on=row.issued_on,
            expires_on=row.expires_on,
            address=row.address,
            district=row.district,
            phones=list(row.phones or []),
            email=row.email,
            owners=list(row.owners or []),
            countries_recruiting=list(row.countries_recruiting or []),
            source_url=row.source_url,
            last_updated=row.last_updated,
        )

    def list_agencies(self) -> list[AgencyRecord]:
        with self._session_factory() as session:
            rows = session.scalars(select(AgencyRow)).all()
            return [self._to_agency(r) for r in rows]

    def get_agency_by_id(self, agency_id: str) -> Optional[AgencyRecord]:
        with self._session_factory() as session:
            row = session.get(AgencyRow, agency_id)
            return self._to_agency(row) if row else None

    def list_owner_events(self) -> list[AgencyOwnerEvent]:
        with self._session_factory() as session:
            rows = session.scalars(select(AgencyOwnerEventRow)).all()
            return [
                AgencyOwnerEvent(
                    agency_id=r.agency_id,
                    agency_name=r.agency_name,
                    owner_name=r.owner_name,
                    event_type=r.event_type,  # type: ignore[arg-type]
                    event_date=r.event_date,
                    source_url=r.source_url,
                )
                for r in rows
            ]

    def list_job_orders(self) -> list[JobOrderRecord]:
        with self._session_factory() as session:
            rows = session.scalars(select(JobOrderRow)).all()
            return [
                JobOrderRecord(
                    id=r.id,
                    agency_id=r.agency_id,
                    foreign_employer=r.foreign_employer,
                    country=r.country,
                    job_category=r.job_category,
                    positions=r.positions,
                    remaining_vacancies=r.remaining_vacancies,
                    min_salary=r.min_salary,
                    min_salary_amount=r.min_salary_amount,
                    min_salary_currency=r.min_salary_currency,
                    facilities=r.facilities,
                    max_chargeable_fee_lkr=r.max_chargeable_fee_lkr,
                    approved_on=r.approved_on,
                    source_url=r.source_url,
                    last_updated=r.last_updated,
                )
                for r in rows
            ]

    def upsert_agencies(self, records: list[AgencyRecord]) -> int:
        """Insert or update agency records by ID/license number."""
        if not records:
            return 0
        with self._session_factory() as session:
            for a in records:
                session.merge(
                    AgencyRow(
                        id=a.id,
                        name=a.name,
                        aliases=a.aliases,
                        license_no=a.license_no,
                        status=a.status,
                        issued_on=a.issued_on,
                        expires_on=a.expires_on,
                        address=a.address,
                        district=a.district,
                        phones=a.phones,
                        email=a.email,
                        owners=a.owners,
                        countries_recruiting=a.countries_recruiting,
                        source_url=a.source_url,
                        last_updated=a.last_updated,
                    )
                )
            session.commit()
        return len(records)

    def upsert_job_orders(self, records: list[JobOrderRecord]) -> int:
        """Insert or update job order records by ID."""
        if not records:
            return 0
        with self._session_factory() as session:
            for j in records:
                session.merge(
                    JobOrderRow(
                        id=j.id,
                        agency_id=j.agency_id,
                        foreign_employer=j.foreign_employer,
                        country=j.country,
                        job_category=j.job_category,
                        positions=j.positions,
                        remaining_vacancies=j.remaining_vacancies,
                        min_salary=j.min_salary,
                        min_salary_amount=j.min_salary_amount,
                        min_salary_currency=j.min_salary_currency,
                        facilities=j.facilities,
                        max_chargeable_fee_lkr=j.max_chargeable_fee_lkr,
                        approved_on=j.approved_on,
                        source_url=j.source_url,
                        last_updated=j.last_updated,
                    )
                )
            session.commit()
        return len(records)

    def list_fee_limits(self) -> list[FeeLimitRecord]:
        with self._session_factory() as session:
            rows = session.scalars(select(FeeLimitRow)).all()
            return [
                FeeLimitRecord(
                    country=r.country,
                    job_category=r.job_category,
                    max_fee_lkr=r.max_fee_lkr,
                    effective_date=r.effective_date,
                    source_url=r.source_url,
                    note=r.note,
                )
                for r in rows
            ]

    def list_contract_rules(self, country: Optional[str] = None) -> list[CountryContractRule]:
        with self._session_factory() as session:
            stmt = select(CountryContractRuleRow)
            rows = session.scalars(stmt).all()
            rules = [
                CountryContractRule(
                    id=r.id,
                    country=r.country,
                    rule_type=r.rule_type,
                    description=r.description,
                    min_salary_usd=r.min_salary_usd,
                    max_daily_hours=r.max_daily_hours,
                    source_url=r.source_url,
                )
                for r in rows
            ]
            if country is None:
                return rules
            target = country.strip().lower()
            return [r for r in rules if r.country.strip().lower() == target]

    def list_contacts(self) -> list[OfficialContact]:
        with self._session_factory() as session:
            rows = session.scalars(select(OfficialContactRow)).all()
            return [
                OfficialContact(
                    id=r.id,
                    body=r.body,
                    purpose=r.purpose,
                    situations=list(r.situations or []),
                    country=r.country,
                    phone=r.phone,
                    url=r.url,
                    language_support=list(r.language_support or ["si", "ta", "en"]),  # type: ignore[arg-type]
                )
                for r in rows
            ]

    def record_check(
        self,
        verdict: RiskVerdict,
        channel: str = "web",
        language: str = "en",
        input_type: str = "text",
    ) -> int:
        """Persist an anonymized check verdict and its findings (zero PII)."""
        with self._session_factory() as session:
            audit = CheckAuditRow(
                channel=channel,
                language=language,
                input_type=input_type,
                verdict=verdict.verdict,
                score=verdict.score,
            )
            audit.findings = [
                CheckFindingRow(
                    checker=f.checker,
                    label=f.label,
                    severity=f.severity,
                    evidence_text=f.evidence_text,
                    source_url=f.source_url,
                )
                for f in verdict.findings
            ]
            session.add(audit)
            session.commit()
            session.refresh(audit)
            return audit.id

    def record_feedback(
        self,
        check_id: int,
        helpful: bool,
        comment: Optional[str] = None,
    ) -> int:
        """Persist worker feedback on a report."""
        with self._session_factory() as session:
            fb = FeedbackRow(check_id=check_id, helpful=helpful, comment=comment)
            session.add(fb)
            session.commit()
            session.refresh(fb)
            return fb.id

    def get_stats(self) -> dict[str, Any]:
        """Return anonymized usage, verdict counts, and data freshness metrics."""
        with self._session_factory() as session:
            total_checks = session.scalar(select(func.count()).select_from(CheckAuditRow)) or 0
            total_agencies = session.scalar(select(func.count()).select_from(AgencyRow)) or 0
            latest_agency_update = session.scalar(select(func.max(AgencyRow.last_updated)))

            verdict_rows = session.execute(
                select(CheckAuditRow.verdict, func.count()).group_by(CheckAuditRow.verdict)
            ).all()
            verdict_counts = {verdict: count for verdict, count in verdict_rows}

            return {
                "total_checks": total_checks,
                "total_agencies": total_agencies,
                "latest_agency_update": (
                    latest_agency_update.isoformat() if latest_agency_update else None
                ),
                "verdict_counts": verdict_counts,
            }
