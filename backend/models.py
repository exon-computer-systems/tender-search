from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class TenderRecord(BaseModel):
    source: str
    record_id: str
    notice_type: str | None = None
    title: str
    publication_date: str
    bid_submission_deadline: str | None = None
    contracting_authority_name: str | None = None
    city: str | None = None
    voivodeship: str | None = None
    cpv_code: str | None = None
    cpv_description: str | None = None
    notice_url: str | None = None
    direct_url: str | None = None
    estimated_value: str | float | int | None = None
    has_fallbacks: bool = False
    raw_data: dict[str, Any] = Field(default_factory=dict)
    is_new: bool = False


class FetchRequest(BaseModel):
    date_from: str
    date_to: str
    notice_type: str = "ContractNotice"
    page_size: int = Field(default=100, ge=1, le=500)
    active_only: bool = True
    include_restricted_sources: bool = False