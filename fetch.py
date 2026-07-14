"""Command-line BZP fetcher; writes data/tenders.json and data/tenders.csv."""
from __future__ import annotations

import argparse
import asyncio

from backend.service import deduplicate, fetch_bzp, keep_active, save_outputs, statistics


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch public e-Zamówienia BZP notices.")
    parser.add_argument("--from", dest="date_from", required=True, help="ISO 8601 start, e.g. 2026-07-01T00:00:00Z")
    parser.add_argument("--to", dest="date_to", required=True, help="ISO 8601 end, e.g. 2026-07-10T23:59:59Z")
    parser.add_argument("--notice-type", default="all", help="BZP NoticeType accepted by the API")
    parser.add_argument("--page-size", type=int, default=100)
    parser.add_argument("--include-inactive", action="store_true")
    args = parser.parse_args()
    fetched = asyncio.run(fetch_bzp(args.date_from, args.date_to, args.notice_type, args.page_size))
    records = deduplicate(fetched if args.include_inactive else keep_active(fetched))
    json_path, csv_path = save_outputs(records)
    print(statistics(records))
    print(f"Saved {json_path} and {csv_path}")


if __name__ == "__main__":
    main()

