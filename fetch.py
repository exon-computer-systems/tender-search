"""Command-line BZP fetcher; writes data/tenders.json and data/tenders.csv."""
from __future__ import annotations

import argparse
import asyncio

from backend import db
from backend.service import LOG_PATH, deduplicate, fetch_bzp, keep_active, log_statistics, save_outputs


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch public e-Zamówienia BZP notices.")
    parser.add_argument("--from", dest="date_from", required=True, help="ISO 8601 start, e.g. 2026-07-01T00:00:00Z")
    parser.add_argument("--to", dest="date_to", required=True, help="ISO 8601 end, e.g. 2026-07-10T23:59:59Z")
    parser.add_argument("--notice-type", default="all", help="BZP NoticeType accepted by the API")
    parser.add_argument("--page-size", type=int, default=100)
    parser.add_argument("--include-inactive", action="store_true")
    args = parser.parse_args()
    db.init_db()
    fetched = asyncio.run(fetch_bzp(args.date_from, args.date_to, args.notice_type, args.page_size))
    db.upsert_records(deduplicate(fetched if args.include_inactive else keep_active(fetched)))
    records = db.get_all_records() if args.include_inactive else keep_active(db.get_all_records())
    json_path, csv_path = save_outputs(records)
    print(log_statistics(records))
    print(f"Saved {json_path} and {csv_path}; statistics appended to {LOG_PATH}")


if __name__ == "__main__":
    main()

