from __future__ import annotations

import asyncio
import csv
import html
import json
import os
import re
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterable

import httpx

from .models import TenderRecord

BZP_URL = os.getenv("BZP_BASE_URL", "https://ezamowienia.gov.pl/mo-board/api/v1/notice")
OUTPUT_DIR = Path(os.getenv("OUTPUT_DIR", "data"))
RETRYABLE_CODES = {429, 500, 502, 503, 504}
URL_PATTERN = re.compile(r"https?://[^\s\"'<>]+", re.I)
CPV_CATEGORIES = {
    "03": "Agriculture & food", "09": "Energy & fuels", "14": "Mining materials",
    "15": "Food & beverages", "18": "Clothing & textiles", "22": "Printing",
    "24": "Chemicals", "30": "IT equipment", "31": "Electrical equipment",
    "32": "Telecommunications", "33": "Medical equipment", "34": "Transport equipment",
    "35": "Security & defence", "37": "Sports & leisure", "38": "Laboratory equipment",
    "39": "Furniture & cleaning", "41": "Water", "42": "Industrial machinery",
    "43": "Mining machinery", "44": "Construction materials", "45": "Construction work",
    "48": "Software & information systems", "50": "Repair & maintenance",
    "51": "Installation services", "55": "Hospitality", "60": "Transport services",
    "63": "Travel & logistics", "64": "Postal & telecom services", "65": "Utilities",
    "66": "Financial services", "70": "Real-estate services", "71": "Architecture & engineering",
    "72": "IT services", "73": "Research & development", "75": "Public administration",
    "79": "Business & legal services", "80": "Education", "85": "Health & social work",
    "90": "Waste & environmental", "92": "Recreation & culture", "98": "Other community services",
}

# This function is redundant as the BZP API always returns a list of dictionaries. A check is needed if other APIs used in the future return a different structure.
def _as_list(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        for key in ("items", "results", "data", "notices"):
            value = payload.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
    return []

# Fix the logic so the function expects only one cpv code in the string received from a json and perhaps a description in polish located in the same string as cpv code (use regex capturing group for that). Next, use the matched patterns in such way that frontend shows them appropriately.
def _cpv_codes(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        text = " ".join(map(str, value))
    else:
        text = str(value)
    return list(dict.fromkeys(re.findall(r"\b\d{8}(?:-\d)?\b", text)))

# This function doesn't work well, as it searches for a URL beginning with http/https and some of the URLs in the BZP HTML body are relative paths. However, it is kept for now as it may find some direct URLs in the future.
def _direct_url(body: Any) -> str | None:
    if not body:
        return None
    plain = html.unescape(str(body))
    match = URL_PATTERN.search(plain)
    return match.group(0).rstrip(".,;") if match else None


def normalize_bzp(item: dict[str, Any]) -> TenderRecord:
    cpv_codes = _cpv_codes(item.get("cpvCode"))
    identifier = item.get("objectId") or item.get("tenderId") or item.get("noticeNumber") or item.get("bzpNumber") # Assign the value of identifier with a single field from fetched json.
    object_id = item.get("objectId")
    return TenderRecord(
        source="BZP", # This shouldn't be hardcoded if other sources are added in the future. 
        record_id=str(identifier or "unknown"),
        notice_type=item.get("noticeType"),
        title=item.get("orderObject"),
        publication_date=item.get("publicationDate"),
        bid_submission_deadline=item.get("submittingOffersDate"),
        contracting_authority_name=item.get("organizationName"),
        city=item.get("organizationCity"),
        voivodeship=item.get("organizationProvince"),
        cpv_codes=cpv_codes, # This needs to be changed so that it fits the fact that API returns only one cpv code per notice.
        industry_categories=list(dict.fromkeys(CPV_CATEGORIES.get(code[:2], "Other") for code in cpv_codes)),
        # The public board routes notice pages by BZP's objectId, not by notice number.
        notice_url=f"https://ezamowienia.gov.pl/mo-client-board/bzp/notice-details/id/{object_id}" if object_id else None,
        direct_url=_direct_url(item.get("htmlBody")),
        estimated_value=item.get("estimatedValue") or item.get("orderValue"), # There's no such field in the BZP API.
        raw_data=item,
    )


async def _get_with_retries(client: httpx.AsyncClient, url: str, params: dict[str, Any], headers: dict[str, str] | None = None) -> Any:
    last_error: Exception | None = None
    for attempt in range(5):
        try:
            response = await client.get(url, params=params, headers=headers)
            if response.status_code not in RETRYABLE_CODES:
                response.raise_for_status()
                return response.json()
            retry_after = response.headers.get("Retry-After")
            try:
                delay = float(retry_after) if retry_after is not None else None
            except (ValueError, TypeError):
                delay = None
            if delay is None:
                delay = min(2**attempt, 16)
        except (httpx.TimeoutException, httpx.NetworkError) as exc:
            last_error = exc
            delay = min(2**attempt, 16)
        if attempt == 4:
            if last_error:
                raise last_error
            response.raise_for_status()  # type: ignore[has-type]
        await asyncio.sleep(delay)
    return []


async def fetch_bzp(date_from: str, date_to: str, notice_type: str, page_size: int) -> list[TenderRecord]:
    params: dict[str, Any] = {"NoticeType": notice_type, "PublicationDateFrom": date_from, "PublicationDateTo": date_to, "PageSize": page_size}
    results: list[TenderRecord] = []
    async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
        while True:
            payload = await _get_with_retries(client, BZP_URL, params)
            page = _as_list(payload)
            results.extend(normalize_bzp(item) for item in page)
            if len(page) < page_size:
                break
            cursor = page[-1].get("searchAfter") or page[-1].get("objectId") # remove searchAfter as BZP API does not support it
            if not cursor: # this is redundant check, but just in case the last item does not have a cursor, we break to avoid infinite loop
                break
            params["SearchAfter"] = cursor
    return results

# TODO: Implement fetch_restricted_sources() to retrieve data from restricted sources if both USER_TOKEN and API_TOKEN are set. Currently, it returns an empty list.
async def fetch_restricted_sources() -> list[TenderRecord]:
    """Reserved for read endpoints approved during formal integration.

    Supplied MO/PP specs primarily describe write/status APIs, so this function
    deliberately does nothing unless a documented read endpoint and both tokens
    are configured. It never submits notices, plans, reports, or CRD events.
    """
    if not (os.getenv("USER_TOKEN") and os.getenv("API_TOKEN")):
        return []
    return []


def _parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def keep_active(records: Iterable[TenderRecord]) -> list[TenderRecord]:
    now = datetime.now(UTC)
    kept: list[TenderRecord] = []
    for record in records:
        deadline = _parse_date(record.bid_submission_deadline)
        publication = _parse_date(record.publication_date)
        if (deadline and deadline >= now) or (not deadline and publication and publication <= now):
            kept.append(record)
    return kept

def deduplicate(records: Iterable[TenderRecord]) -> list[TenderRecord]:
    seen_ids: set[tuple[str, str]] = set()
    seen_titles: set[str] = set()
    output: list[TenderRecord] = []
    for record in records:
        key = (record.source, record.record_id)
        title = re.sub(r"\s+", " ", (record.title or "").strip().casefold())
        if key in seen_ids or (title and title in seen_titles):
            continue
        seen_ids.add(key)
        if title:
            seen_titles.add(title)
        output.append(record)
    return output


def statistics(records: Iterable[TenderRecord]) -> dict[str, Any]:
    records = list(records)
    sources = Counter(record.source for record in records)
    categories = Counter(category for record in records for category in record.industry_categories) # each record has only one category, so this needs to be changed appropriately to that
    return {"records": len(records), "by_source": dict(sources), "top_cpv_categories": dict(categories.most_common(10)), "direct_urls_found": sum(bool(record.direct_url) for record in records)} # consider changing top_cpv_categories to cpv_categories as filtering categories by top 10 can be done in frontend without losing any data


def save_outputs(records: list[TenderRecord]) -> tuple[Path, Path]:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    json_path, csv_path = OUTPUT_DIR / "tenders.json", OUTPUT_DIR / "tenders.csv"
    serialised = [record.model_dump(mode="json") for record in records]
    json_path.write_text(json.dumps(serialised, ensure_ascii=False, indent=2), encoding="utf-8")
    columns = [name for name in TenderRecord.model_fields if name != "raw_data"]
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for row in serialised:
            writer.writerow({key: json.dumps(row[key], ensure_ascii=False) if isinstance(row[key], (dict, list)) else row[key] for key in columns})
    return json_path, csv_path
