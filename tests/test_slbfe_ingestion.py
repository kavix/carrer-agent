"""Tests for Redis/memory cache and SLBFE HTML parsers & ingestion pipeline."""

from pathlib import Path

from carrer_agent.cache import SafeMigrateCache
from carrer_agent.ingestion.parsers import (
    parse_active_job_orders,
    parse_suspended_agencies,
    parse_valid_agencies,
)
from carrer_agent.repositories.sql_repository import SqlSafeMigrateRepository

SAMPLE_SUSPENDED_HTML = """
<table>
  <tr><th>SNo</th><th>Agency</th><th>Licence No .</th><th>Address</th><th>Status</th></tr>
  <tr><td>1.</td><td>A &amp; A TRAVELS</td><td>1890</td><td>COLOMBO 10</td><td>- (Cancelled Agency)</td></tr>
  <tr><td>2.</td><td>TEST SUSPENDED MANPOWER</td><td>2222</td><td>KURUNEGALA</td><td>Temporarily Suspended</td></tr>
</table>
"""

SAMPLE_VALID_HTML = """
<table>
  <tr>
    <td>
      ASIALINK INTERNATIONAL (PVT) LTD (Labour Licence No : 0670 )
      Licencee: Mr. KAMAL PERERA
      Address: NO. 10, GALLE ROAD, COLOMBO 03
      Tel: 011-2345678
    </td>
  </tr>
</table>
"""

SAMPLE_JOBS_HTML = """
<table>
  <tr>
    <td>Agency Details</td><td>Country and Job category</td><td>Minimum Salary</td>
    <td>Approved Vacancies by SLBFE</td><td>Registered</td><td>No. of vacancies not yet filled</td>
    <td>Other facilities</td><td>Maximum Chargable Amount</td>
  </tr>
  <tr>
    <td>0670 - ASIALINK INTERNATIONAL (PVT) LTD</td>
    <td>U A E - Waiter - General</td>
    <td>AED 1500</td>
    <td>20</td>
    <td>5</td>
    <td>15</td>
    <td>Food, Accommodation, Air Ticket</td>
    <td>LKR 95,000.00</td>
  </tr>
</table>
"""


def test_cache_falls_back_to_memory_when_redis_unavailable() -> None:
    """Cache uses in-memory TTL store cleanly if Redis is not running."""
    cache = SafeMigrateCache(redis_url="redis://127.0.0.1:63999/0")
    assert cache.backend_name == "memory"
    cache.set_json("k1", {"ok": True}, ttl_seconds=60)
    assert cache.get_json("k1") == {"ok": True}
    cache.delete("k1")
    assert cache.get_json("k1") is None


def test_parsers_extract_suspended_valid_and_job_orders(tmp_path: Path) -> None:
    """HTML parsers extract SLBFE agencies and 8-column job orders accurately."""
    susp = parse_suspended_agencies(SAMPLE_SUSPENDED_HTML)
    assert len(susp) == 2
    assert susp[0].status == "cancelled"
    assert susp[1].status == "suspended"

    valid = parse_valid_agencies(SAMPLE_VALID_HTML)
    assert len(valid) == 1
    assert valid[0].license_no == "0670"
    assert "+94112345678" in valid[0].phones

    jobs = parse_active_job_orders(SAMPLE_JOBS_HTML)
    assert len(jobs) == 1
    assert jobs[0].agency_id == "slbfe-0670"
    assert jobs[0].min_salary_currency == "AED"
    assert jobs[0].min_salary_amount == 1500.0
    assert jobs[0].remaining_vacancies == 15
    assert jobs[0].max_chargeable_fee_lkr == 95000.0

    repo = SqlSafeMigrateRepository(database_url=f"sqlite:///{tmp_path / 'ingest.db'}")
    repo.create_tables()
    assert repo.upsert_agencies(valid + susp) == 3
    assert repo.upsert_job_orders(jobs) == 1
