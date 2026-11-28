"""End-to-end SLBFE live data ingestion pipeline and CLI."""

import argparse
from typing import Optional

from pydantic import BaseModel

from carrer_agent.ingestion.parsers import (
    parse_active_job_orders,
    parse_suspended_agencies,
    parse_valid_agencies,
)
from carrer_agent.ingestion.slbfe_client import SlbfeHttpClient
from carrer_agent.repositories import SqlSafeMigrateRepository, get_repository

SLBFE_SUSPENDED_URL = "https://applications.slbfe.lk/feb/la/la_suspended.asp"
SLBFE_ALPHA_URL_TEMPLATE = "https://applications.slbfe.lk/feb/la/la_details.asp?agency={letter}"
SLBFE_COUNTRY_VACANCY_URLS: list[str] = [
    "https://applications.slbfe.lk/feb/feo/actjobsjsearchdisplay.asp?cn=002&aprvno=U%20A%20E",
    "https://applications.slbfe.lk/feb/feo/actjobsjsearchdisplay.asp?cn=001&aprvno=Saudi%20Arabia",
    "https://applications.slbfe.lk/feb/feo/actjobsjsearchdisplay.asp?cn=005&aprvno=Kuwait",
    "https://applications.slbfe.lk/feb/feo/actjobsjsearchdisplay.asp?cn=006&aprvno=Qatar",
]


class IngestionSummary(BaseModel):
    """Counts of SLBFE records ingested per source."""

    valid_agencies_upserted: int = 0
    suspended_agencies_upserted: int = 0
    job_orders_upserted: int = 0
    cache_backend: str = "memory"


def ingest_slbfe_all(
    repository: Optional[SqlSafeMigrateRepository] = None,
    client: Optional[SlbfeHttpClient] = None,
    letters: str = "ABCDEFGHIJKLMNOPQRSTUVWXYZ",
    include_vacancies: bool = True,
    force_refresh: bool = False,
) -> IngestionSummary:
    """Ingest live SLBFE agencies (valid + suspended/cancelled) and active job orders."""
    repo = repository or get_repository()
    http = client or SlbfeHttpClient()

    valid_count = 0
    for letter in letters.upper():
        if not letter.isalpha():
            continue
        url = SLBFE_ALPHA_URL_TEMPLATE.format(letter=letter)
        html = http.fetch_html(url, force_refresh=force_refresh)
        agencies = parse_valid_agencies(html, source_url=url)
        valid_count += repo.upsert_agencies(agencies)

    susp_html = http.fetch_html(SLBFE_SUSPENDED_URL, force_refresh=force_refresh)
    susp_agencies = parse_suspended_agencies(susp_html, source_url=SLBFE_SUSPENDED_URL)
    susp_count = repo.upsert_agencies(susp_agencies)

    jobs_count = 0
    if include_vacancies:
        for url in SLBFE_COUNTRY_VACANCY_URLS:
            job_html = http.fetch_html(url, force_refresh=force_refresh)
            jobs = parse_active_job_orders(job_html, source_url=url)
            jobs_count += repo.upsert_job_orders(jobs)

    return IngestionSummary(
        valid_agencies_upserted=valid_count,
        suspended_agencies_upserted=susp_count,
        job_orders_upserted=jobs_count,
        cache_backend=http.cache.backend_name,
    )


def cli_main() -> None:
    """CLI entry point for `uv run safemigrate-ingest`."""
    parser = argparse.ArgumentParser(description="Ingest live SLBFE data into SafeMigrate DB.")
    parser.add_argument(
        "--letters",
        default="ABCDEFGHIJKLMNOPQRSTUVWXYZ",
        help="Alphabetical agency pages to ingest (e.g., 'A' or 'ABCDEFGHIJKLMNOPQRSTUVWXYZ').",
    )
    parser.add_argument("--skip-vacancies", action="store_true", help="Skip active job orders.")
    parser.add_argument("--force-refresh", action="store_true", help="Bypass Redis/memory cache.")
    args = parser.parse_args()

    summary = ingest_slbfe_all(
        letters=args.letters,
        include_vacancies=not args.skip_vacancies,
        force_refresh=args.force_refresh,
    )
    print(summary.model_dump_json(indent=2))
