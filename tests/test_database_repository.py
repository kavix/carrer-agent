"""Tests for the SQLAlchemy SafeMigrate repository (SQLite/Postgres)."""

from pathlib import Path

from carrer_agent.models.schemas import Finding
from carrer_agent.repositories.sql_repository import SqlSafeMigrateRepository
from carrer_agent.tools.agency import lookup_agency
from carrer_agent.tools.scoring import calculate_risk_score


def test_sql_repository_creates_seeds_and_queries(tmp_path: Path) -> None:
    """Verify table creation, idempotent seeding, and agency lookups."""
    db_file = tmp_path / "test_safemigrate.db"
    repo = SqlSafeMigrateRepository(database_url=f"sqlite:///{db_file}")
    repo.create_tables()
    repo.seed_if_empty()
    # Calling seed_if_empty twice must not duplicate rows.
    repo.seed_if_empty()

    assert len(repo.list_agencies()) == 5
    assert repo.get_agency_by_id("ag-001") is not None
    assert len(repo.list_job_orders()) == 3
    assert len(repo.list_fee_limits()) == 5
    assert len(repo.list_contract_rules("UAE")) == 1
    assert len(repo.list_contacts()) >= 50

    agency = lookup_agency(repo, name="Lanka Horizen", phone="0112345678")
    assert agency.agency_id == "ag-001"


def test_sql_repository_records_anonymized_checks_and_feedback(tmp_path: Path) -> None:
    """Verify anonymized check audits, feedback, and admin stats."""
    db_file = tmp_path / "test_audit.db"
    repo = SqlSafeMigrateRepository(database_url=f"sqlite:///{db_file}")
    repo.create_tables()
    repo.seed_if_empty()

    verdict = calculate_risk_score(
        [
            Finding(
                checker="agency",
                label="agency_not_found",
                severity="high",
                points=40,
                evidence_text="Not found on SLBFE list.",
                source_url="https://www.slbfe.lk/",
            )
        ]
    )
    check_id = repo.record_check(verdict, channel="web", language="si", input_type="text")
    fb_id = repo.record_feedback(check_id, helpful=True, comment="Very clear")
    assert check_id >= 1
    assert fb_id >= 1

    stats = repo.get_stats()
    assert stats["total_checks"] == 1
    assert stats["total_agencies"] == 5
    assert stats["verdict_counts"]["Check these points"] == 1
