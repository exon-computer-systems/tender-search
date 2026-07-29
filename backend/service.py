from __future__ import annotations

import asyncio
import csv
import html
import json
import logging
import os
import re
from collections import Counter
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Iterable

import httpx

from .models import TenderRecord

BZP_URL = os.getenv("BZP_BASE_URL", "https://ezamowienia.gov.pl/mo-board/api/v1/notice")
OUTPUT_DIR = Path(os.getenv("OUTPUT_DIR", "data"))
LOG_PATH = Path(os.getenv("STATS_LOG_PATH", "logs/statistics.log"))
RETRYABLE_CODES = {429, 500, 502, 503, 504}
URL_PATTERN = re.compile(r"(?:https?://|www\.)[^\s\"'<>]+", re.I)
CPV_PATTERN = re.compile(r"(\d{8}-\d)\s*(?:\(([^)]+)\))?")


def _parse_cpv(value: Any) -> tuple[str | None, str | None]:
    if not value:
        return None, None
    match = CPV_PATTERN.search(str(value))
    if not match:
        return None, None
    code, description = match.groups()
    return code, description

def _direct_url(body: Any) -> str | None:
    if not body:
        return None
    plain = html.unescape(str(body))
    match = URL_PATTERN.search(plain)
    if not match:
        return None
    url = match.group(0).rstrip(".,;")
    return url if url.lower().startswith(("http://", "https://")) else f"https://{url}"


def normalize_bzp(item: dict[str, Any]) -> TenderRecord:
    cpv_code, cpv_description = _parse_cpv(item.get("cpvCode"))
    identifier = item.get("objectId") or item.get("tenderId") or item.get("noticeNumber") or item.get("bzpNumber")
    object_id = item.get("objectId")

    title = item.get("orderObject")
    publication_date = item.get("publicationDate")
    has_fallbacks = False

    if not title:
        title = "[Brak tytułu]"
        has_fallbacks = True

    if not publication_date:
        publication_date = "[Data niedostępna]"
        has_fallbacks = True

    return TenderRecord(
        source="BZP", # This shouldn't be hardcoded if other sources are added in the future.
        record_id=str(identifier or "unknown"),
        notice_type=item.get("noticeType"),
        title=title,
        publication_date=publication_date,
        bid_submission_deadline=item.get("submittingOffersDate"),
        contracting_authority_name=item.get("organizationName"),
        city=item.get("organizationCity"),
        voivodeship=item.get("organizationProvince"),
        cpv_code=cpv_code,
        cpv_description=cpv_description,
        notice_url=f"https://ezamowienia.gov.pl/mo-client-board/bzp/notice-details/id/{object_id}" if object_id else None,
        direct_url=_direct_url(item.get("htmlBody")),
        has_fallbacks=has_fallbacks,
        raw_data=item,
    )


async def _get_with_retries(client: httpx.AsyncClient, url: str, params: dict[str, Any], headers: dict[str, str] | None = None) -> Any:
    last_error: Exception | None = None
    response: httpx.Response | None = None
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
            if response is not None:
                response.raise_for_status()
            else:
                raise RuntimeError("Failed to get response after 5 retries")
        await asyncio.sleep(delay)
    return []


async def fetch_bzp(date_from: str, date_to: str, notice_type: str, page_size: int) -> list[TenderRecord]:
    params: dict[str, Any] = {"NoticeType": notice_type, "PublicationDateFrom": date_from, "PublicationDateTo": date_to, "PageSize": page_size}
    results: list[TenderRecord] = []
    async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
        while True:
            payload = await _get_with_retries(client, BZP_URL, params)
            page = [item for item in payload if isinstance(item, dict)] if isinstance(payload, list) else []
            results.extend(normalize_bzp(item) for item in page)
            if len(page) < page_size:
                break
            cursor = page[-1].get("objectId")
            if not cursor:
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
        is_fallback_pub_date = record.publication_date.startswith('[')
        publication = _parse_date(record.publication_date) if not is_fallback_pub_date else None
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
    categories = Counter(record.cpv_description for record in records if record.cpv_description)
    return {"records": len(records), "by_source": dict(sources), "top_cpv_categories": dict(categories.most_common(10)), "direct_urls_found": sum(bool(record.direct_url) for record in records)} # consider changing top_cpv_categories to cpv_categories as filtering categories by top 10 can be done in frontend without losing any data


_stats_logger: logging.Logger | None = None


def _get_stats_logger() -> logging.Logger:
    global _stats_logger
    if _stats_logger is None:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        logger = logging.getLogger("tender_search.statistics")
        logger.setLevel(logging.INFO)
        logger.propagate = False
        handler = RotatingFileHandler(LOG_PATH, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        logger.addHandler(handler)
        _stats_logger = logger
    return _stats_logger


def log_statistics(records: Iterable[TenderRecord]) -> dict[str, Any]:
    """Append one run's statistics to LOG_PATH as a timestamped JSON line and return them."""
    stats = statistics(records)
    _get_stats_logger().info(json.dumps(stats, ensure_ascii=False, sort_keys=True))
    return stats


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
