from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from .models import FetchRequest, TenderRecord
from .service import deduplicate, fetch_bzp, fetch_restricted_sources, keep_active, save_outputs, statistics

app = FastAPI(title="Tender Search API", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"], allow_methods=["*"], allow_headers=["*"])
records: list[TenderRecord] = []

# TODO: Secure the API endpoints with authentication and authorization mechanisms to prevent unauthorized access and ensure data privacy.

@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/fetch")
async def fetch(request: FetchRequest) -> dict:
    global records
    try:
        collected = await fetch_bzp(request.date_from, request.date_to, request.notice_type, request.page_size)
        if request.include_restricted_sources:
            collected.extend(await fetch_restricted_sources())
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"BZP API request failed: {exc}") from exc # This is a too generic exception, as it doesn't tell if fetch_bzp() failed or fetch_restricted_sources() failed. But for now, we can keep it simple and just return a 502 error if either of them fails. In the future, we can improve this by returning a more specific error message based on which function failed.
    if request.active_only:
        collected = keep_active(collected)
    records = deduplicate(collected)
    save_outputs(records)
    return {"statistics": statistics(records), "records": records}

# Investigate on how this function is used in the frontend, as I'm not sure how it is used cosnsidering appearance of the "q" parameter. 
@app.get("/api/tenders")
def tenders(q: str = Query(default="")) -> list[TenderRecord]:
    term = q.casefold().strip()
    if not term:
        return records
    return [record for record in records if term in " ".join(filter(None, [record.title, record.contracting_authority_name, record.city, " ".join(record.cpv_codes)])).casefold()] # Change '" ".join(record.cpv_codes)' so it fits the fact that API returns only one cpv code per notice.


@app.get("/api/statistics")
def get_statistics() -> dict:
    return statistics(records)

# Consider if this this function is desired.
@app.get("/api/export/{format}")
def export(format: str) -> FileResponse:
    paths = save_outputs(records)
    path = paths[0] if format == "json" else paths[1] if format == "csv" else None
    if path is None:
        raise HTTPException(status_code=404, detail="Supported formats: json, csv")
    return FileResponse(path, filename=path.name)


@app.get("/")
def root() -> dict[str, str]:
    return {"message": "Tender Search API — visit the React app on http://localhost:5173"}

