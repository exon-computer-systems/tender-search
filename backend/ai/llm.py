"""Ask an OpenAI model for an opinion on a public tender."""

import os
from typing import TypedDict

from openai import OpenAI

from dotenv import load_dotenv
from pathlib import Path

import json

from ..models import TenderRecord

script_dir = Path(__file__).parent
project_root = script_dir.parent
env_path = project_root / ".env"

load_dotenv(env_path)

MODEL = "gpt-5.6-luna"
SYSTEM_PROMPT = """
Analizujesz ogłoszenia o zamówieniach publicznych w sposób obiektywny. Porównaj
zamówienie z dostarczonym profilem firmy i przydziel wynik dopasowania od 0 do 100,
gdzie 0 oznacza brak dopasowania, a 100 oznacza doskonałe dopasowanie. Wyjaśnij
wynik w jednym zdaniu.

Zawsze podawaj odpowiedź w formacie JSON w następującej strukturze:
{
    "score": "<liczba całkowita 0-100>",
    "justification": "<jedno zdanie po polsku>"
}
"""

MISSING_VALUE = "brak danych"


class TenderAnalysis(TypedDict):
	score: int
	justification: str


def _clamp_score(score: int) -> int:
	return max(0, min(100, score))


def _format_tender(tender: TenderRecord) -> str:
	"""Render the tender fields the model is allowed to see, one per line."""
	cpv = " ".join(part for part in (tender.cpv_code, tender.cpv_description) if part)
	fields = (
		("Tytuł", tender.title),
		("CPV", cpv),
	)
	return "\n".join(f"{label}: {value.strip() if value and value.strip() else MISSING_VALUE}" for label, value in fields)


def _parse_tender_analysis(content: str) -> TenderAnalysis:
	data = json.loads(content)
	if not isinstance(data, dict):
		raise RuntimeError(f"Expected a JSON object, got {type(data).__name__}")

	try:
		score = _clamp_score(int(data["score"]))
	except (KeyError, TypeError, ValueError) as exc:
		raise RuntimeError(f"Invalid or missing 'score' in model response: {data!r}") from exc

	justification = data.get("justification")
	if not isinstance(justification, str) or not justification.strip():
		raise RuntimeError(f"Invalid or missing 'justification' in model response: {data!r}")

	return TenderAnalysis(score=score, justification=justification)


def analyze_tender(
	tender: TenderRecord,
	company_profile: str,
	model: str = MODEL,
) -> TenderAnalysis:
	"""Return a concise, structured analysis of *tender* for a company profile.

	The API key is read from the ``OPENAI_API_KEY`` environment variable.
	"""
	if not tender.title or not tender.title.strip():
		raise ValueError("Tender title must not be empty")

	if not company_profile or not company_profile.strip():
		raise ValueError("Company profile must not be empty")

	print(f"Analyzing tender: {tender.title}")

	client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))
	response = client.chat.completions.create(
		model=model,
		messages=[
			{
				"role": "system",
				"content": SYSTEM_PROMPT,
			},
			{
				"role": "user",
				"content": f"Profil firmy:\n{company_profile}\n\n"
				f"Ogłoszenie:\n{_format_tender(tender)}",
			},
		],
	)

	content = response.choices[0].message.content
	if not content:
		raise RuntimeError("The model returned an empty response")
	return _parse_tender_analysis(content)
