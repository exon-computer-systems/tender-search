from .models import TenderRecord
import datetime as dt
import asyncio
from dotenv import load_dotenv
from pathlib import Path

from .ai.llm import analyze_tender
from .db import (
    get_analyzed_tender_keys,
    get_record_by_source_and_record_id,
    init_db,
    list_users,
    upsert_records,
    insert_results_of_tender_analysis,
)
from .service import fetch_bzp

from email.message import EmailMessage
import os
import smtplib

script_dir = Path(__file__).parent
project_root = script_dir.parent
env_path = project_root / ".env"

load_dotenv(env_path)

company_profile_path = project_root / "company_profile.txt"


def fetch_tenders_from_yesterday() -> list[TenderRecord]:
    """Fetch tenders from yesterday from BZP."""
    yesterday = dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=1)
    date_from = dt.datetime.combine(yesterday, dt.time.min, tzinfo=dt.timezone.utc)
    date_to = dt.datetime.combine(yesterday, dt.time.max, tzinfo=dt.timezone.utc)
    try:
        bzp_records = asyncio.run(fetch_bzp(date_from.isoformat(), date_to.isoformat(), "ContractNotice", 100))
        upsert_records(bzp_records)
    except Exception as e:
        print(f"Error fetching tenders from yesterday: {e}")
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


def send_emails(analysis_results: list[dict], analysis_score_threshold: int) -> None:
    """Send recommended tenders by AI to employees."""
    data_to_be_sent = []
    for result in analysis_results:
        if result["analysis"]["score"] < analysis_score_threshold:
            continue

        try:
            record = get_record_by_source_and_record_id(result["source"], result["record_id"])
            if record is None:
                raise Exception
        except Exception as e:
            print(f"Error retrieving record for {result['source']}/{result['record_id']}: no record of this id was found in the database")
            continue

        data_to_be_sent.append({
            "tender_title": record.title,
            "score": result["analysis"]["score"],
            "justification": result["analysis"]["justification"],
            "link_to_tender_notice_on_ezamowienia_platform": record.notice_url
        })

    if not data_to_be_sent:
        print("No analyzed tenders achieved higher or equal score to the recommendation threshold's value, so no recommended tenders were sent.")
        return

    recipients = [user["email"] for user in list_users() if user["is_active"]]
    if not recipients:
        print("No active employees to send tender recommendations to.")
        return

    body_lines = ["Nowe zamówienia dopasowane do profilu firmy:\n"]
    for item in data_to_be_sent:
        body_lines.append(
            f"- {item['tender_title']}\n"
            f"  Uzasadnienie: {item['justification']}\n"
            f"  Link: {item['link_to_tender_notice_on_ezamowienia_platform']}\n"
        )
    body = "\n".join(body_lines)

    smtp_host = os.environ["SMTP_HOST"]
    smtp_port = int(os.environ.get("SMTP_PORT", "587"))
    smtp_user = os.environ["SMTP_USER"]
    smtp_password = os.environ["SMTP_PASSWORD"]
    email_from = os.environ.get("EMAIL_FROM", smtp_user)

    message = EmailMessage()
    message["From"] = email_from
    message["To"] = ", ".join(recipients)
    message["Subject"] = "Rekomendowane zamówienia publiczne"
    message.set_content(body)

    with smtplib.SMTP(smtp_host, smtp_port) as server:
        server.starttls()
        server.login(smtp_user, smtp_password)
        server.send_message(message)


def main():
    init_db()

    with open(company_profile_path, 'r') as f:
        company_profile = f.read()

    tenders = fetch_tenders_from_yesterday()
    samples_to_analyze = int(os.environ.get("SAMPLES_TO_ANALYZE", "50"))
    analysis_results = analyze_tenders(tenders, company_profile, samples_to_analyze)

    analysis_score_threshold = int(os.environ.get("ANALYSIS_SCORE_THRESHOLD", "70"))
    send_emails(analysis_results, analysis_score_threshold)


if __name__ == "__main__":
    main()