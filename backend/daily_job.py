from .models import TenderRecord
import datetime as dt
import asyncio
from dotenv import load_dotenv
from pathlib import Path

from .ai.llm import analyze_tender
from .db import (
    get_analyzed_tender_keys,
    init_db,
    upsert_records,
    insert_results_of_tender_analysis,
)
from .service import fetch_bzp

script_dir = Path(__file__).parent
project_root = script_dir.parent
env_path = project_root / ".env"

load_dotenv(env_path)

company_profile_path = project_root / "company_profile.txt"


def fetch_tenders_from_today() -> list[TenderRecord]:
    """Fetch tenders from today from BZP."""
    today = dt.datetime.now(dt.timezone.utc).date()
    date_from = dt.datetime.combine(today, dt.time.min, tzinfo=dt.timezone.utc)
    date_to = dt.datetime.combine(today, dt.time.max, tzinfo=dt.timezone.utc)
    try:
        bzp_records = asyncio.run(fetch_bzp(date_from.isoformat(), date_to.isoformat(), "ContractNotice", 100))
        upsert_records(bzp_records)
    except Exception as e:
        print(f"Error fetching tenders from today: {e}")
        bzp_records = []
    return bzp_records


def analyze_tenders(tenders: list[TenderRecord], company_profile: str, samples_to_analyze: int) -> list[dict]:
    """Analyze tenders not yet analyzed, and store the results in the database."""
    analyzed_keys = get_analyzed_tender_keys()
    unanalyzed_tenders = [t for t in tenders if (t.source, t.record_id) not in analyzed_keys]

    analysis_results = []
    for tender in unanalyzed_tenders[:samples_to_analyze]:
        try:
            analysis = analyze_tender(tender.title, company_profile)
            analysis_results.append({
                "source": tender.source,
                "record_id": tender.record_id,
                "analysis": analysis,
            })
        except Exception as e:
            print(f"Error analyzing tender {tender.record_id}: {e}")
    insert_results_of_tender_analysis(analysis_results)
    return analysis_results


def send_emails():
    """Send recommended tenders by AI to employees."""
    pass


def main():
    init_db()

    with open(company_profile_path, 'r') as f:
        company_profile = f.read()

    tenders = fetch_tenders_from_today()
    samples_to_analyze = int(os.environ.get("SAMPLES_TO_ANALYZE", "50"))
    analysis_results = analyze_tenders(tenders, company_profile, samples_to_analyze)


if __name__ == "__main__":
    main()