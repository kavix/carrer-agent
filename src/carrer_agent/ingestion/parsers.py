"""BeautifulSoup HTML parsers for official SLBFE agency and job order pages."""

import hashlib
import re
from datetime import date, timedelta
from typing import Optional

from bs4 import BeautifulSoup

from carrer_agent.models.schemas import AgencyRecord, AgencyStatus, JobOrderRecord
from carrer_agent.tools.agency import normalize_lk_phone

_LICENSE_BLOCK_RE = re.compile(
    r"(?P<name>[A-Z0-9&.,'()/\-\s]+?)\s*\(\s*Labour\s+Licence\s+No\s*:\s*(?P<lic>[A-Za-z0-9\-]+)\s*\)",
    re.IGNORECASE,
)
_LICENCEE_RE = re.compile(r"Licencee\s*:\s*(?P<owner>[^:\n]+?)(?=Address\s*:|Tel\s*:|$)", re.IGNORECASE)
_ADDRESS_RE = re.compile(r"Address\s*:\s*(?P<addr>.+?)(?=Tel\s*:|Mobile\s*:|Fax\s*:|E-?mail\s*:|Expiry|$)", re.IGNORECASE)
_PHONE_RE = re.compile(r"(?:\+?94|0)\d[\d\s\-]{7,12}\d")
_MONEY_RE = re.compile(r"([A-Z]{2,4})?\s*([\d,]+(?:\.\d+)?)")


def _clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _parse_number(raw: str) -> Optional[float]:
    cleaned = raw.replace(",", "")
    m = re.search(r"(\d+(?:\.\d+)?)", cleaned)
    if not m:
        return None
    try:
        return float(m.group(1))
    except ValueError:
        return None


def _parse_int(raw: str) -> Optional[int]:
    val = _parse_number(raw)
    return int(val) if val is not None else None


def parse_suspended_agencies(
    html: str,
    source_url: str = "https://applications.slbfe.lk/feb/la/la_suspended.asp",
    today: Optional[date] = None,
) -> list[AgencyRecord]:
    """Parse `la_suspended.asp` into AgencyRecord entries with suspended/cancelled status."""
    ref_date = today or date.today()
    soup = BeautifulSoup(html, "html.parser")
    records: list[AgencyRecord] = []
    seen_ids: set[str] = set()

    for tr in soup.find_all("tr"):
        cells = [_clean_text(td.get_text(" ", strip=True)) for td in tr.find_all(["td", "th"])]
        if len(cells) < 5:
            continue

        # Data rows start with SNo like "1." or "12."
        if not re.match(r"^\d+\.?$", cells[0]):
            continue

        name = cells[1]
        license_no = cells[2]
        address = cells[3]
        raw_status = cells[4].lower()
        if not name or not license_no:
            continue

        status: AgencyStatus = "cancelled" if "cancel" in raw_status else "suspended"
        agency_id = f"slbfe-{license_no.strip()}"
        if agency_id in seen_ids:
            continue
        seen_ids.add(agency_id)

        records.append(
            AgencyRecord(
                id=agency_id,
                name=name,
                aliases=[name],
                license_no=license_no.strip(),
                status=status,
                issued_on=ref_date - timedelta(days=365),
                expires_on=ref_date - timedelta(days=1),
                address=address,
                phones=[],
                owners=[],
                source_url=source_url,
                last_updated=ref_date,
            )
        )

    return records


def parse_valid_agencies(
    html: str,
    source_url: str = "https://applications.slbfe.lk/feb/la/la_details.asp",
    today: Optional[date] = None,
) -> list[AgencyRecord]:
    """Parse `la_details.asp?agency=A..Z` or `la_detailsvalid.asp` agency blocks."""
    ref_date = today or date.today()
    soup = BeautifulSoup(html, "html.parser")
    records: list[AgencyRecord] = []
    seen_ids: set[str] = set()

    for td in soup.find_all("td"):
        block = _clean_text(td.get_text(" ", strip=True))
        if "Labour Licence No" not in block:
            continue

        m = _LICENSE_BLOCK_RE.search(block)
        if not m:
            continue

        name = _clean_text(m.group("name"))
        license_no = _clean_text(m.group("lic"))
        if not name or not license_no:
            continue

        agency_id = f"slbfe-{license_no}"
        if agency_id in seen_ids:
            continue
        seen_ids.add(agency_id)

        owner_match = _LICENCEE_RE.search(block)
        owners = [_clean_text(owner_match.group("owner"))] if owner_match else []

        addr_match = _ADDRESS_RE.search(block)
        address = _clean_text(addr_match.group("addr")) if addr_match else "Sri Lanka"

        raw_phones = _PHONE_RE.findall(block)
        phones = list(dict.fromkeys(normalize_lk_phone(p) for p in raw_phones if normalize_lk_phone(p)))

        records.append(
            AgencyRecord(
                id=agency_id,
                name=name,
                aliases=[name],
                license_no=license_no,
                status="active",
                issued_on=ref_date - timedelta(days=180),
                expires_on=ref_date + timedelta(days=185),
                address=address,
                phones=phones,
                owners=owners,
                source_url=source_url,
                last_updated=ref_date,
            )
        )

    return records


def parse_active_job_orders(
    html: str,
    source_url: str = "https://applications.slbfe.lk/feb/feo/actjobsjsearchdisplay.asp",
    today: Optional[date] = None,
) -> list[JobOrderRecord]:
    """Parse the 8-column `actjobsjsearchdisplay.asp` active job orders table."""
    ref_date = today or date.today()
    soup = BeautifulSoup(html, "html.parser")
    records: list[JobOrderRecord] = []

    for tr in soup.find_all("tr"):
        cells = [_clean_text(td.get_text(" ", strip=True)) for td in tr.find_all("td")]
        if len(cells) < 8:
            continue
        # Skip header row
        if "minimum salary" in cells[2].lower() or "agency details" in cells[0].lower():
            continue

        agency_details = cells[0]
        country_and_job = cells[1]
        min_salary_raw = cells[2]
        approved_raw = cells[3]
        remaining_raw = cells[5]
        facilities = cells[6]
        max_fee_raw = cells[7]

        if not agency_details or not country_and_job:
            continue

        lic_match = re.search(r"\b(\d{3,5})\b", agency_details)
        agency_id = f"slbfe-{lic_match.group(1)}" if lic_match else "slbfe-unknown"

        # Split "U A E - Waiter - General" or "Romania / Factory Worker" if possible
        parts = re.split(r"\s*[-/]\s*", country_and_job, maxsplit=1)
        country = parts[0].strip() if parts else country_and_job
        job_category = parts[1].strip() if len(parts) > 1 else country_and_job

        salary_match = _MONEY_RE.search(min_salary_raw)
        min_salary_currency = salary_match.group(1) if salary_match and salary_match.group(1) else None
        min_salary_amount = _parse_number(salary_match.group(2)) if salary_match else None

        positions = _parse_int(approved_raw) or 1
        remaining = _parse_int(remaining_raw)
        max_fee_lkr = _parse_number(max_fee_raw)

        digest = hashlib.sha1(
            f"{agency_id}|{country}|{job_category}|{min_salary_raw}".encode("utf-8")
        ).hexdigest()[:12]

        records.append(
            JobOrderRecord(
                id=f"slbfe-jo-{digest}",
                agency_id=agency_id,
                foreign_employer=agency_details[:120],
                country=country,
                job_category=job_category,
                positions=positions,
                remaining_vacancies=remaining,
                min_salary=min_salary_raw or None,
                min_salary_amount=min_salary_amount,
                min_salary_currency=min_salary_currency,
                facilities=facilities or None,
                max_chargeable_fee_lkr=max_fee_lkr,
                approved_on=ref_date,
                source_url=source_url,
                last_updated=ref_date,
            )
        )

    return records
