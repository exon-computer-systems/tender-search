from __future__ import annotations

from fastapi import Cookie, Depends, FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware

from . import auth, db
from .auth import LoginRequest, RegisterRequest, UserOut, get_current_user
from .models import FetchRequest, TenderRecord
from .service import deduplicate, fetch_bzp, fetch_restricted_sources, keep_active, log_statistics, save_outputs, statistics

app = FastAPI(title="Tender Search API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
    allow_credentials=True,
)
db.init_db()

# TODO: Secure the /api/fetch, /api/tenders, and /api/statistics endpoints (currently open to anyone).

@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/auth/register", response_model=UserOut, status_code=201)
def register(request: RegisterRequest) -> UserOut:
    if db.get_user_by_email(request.email) is not None:
        raise HTTPException(status_code=409, detail="Ten adres e-mail jest już zarejestrowany.")
    user_id = db.create_user(request.email, auth.hash_password(request.password))
    return UserOut(id=user_id, email=request.email)


@app.post("/api/auth/login", response_model=UserOut)
def login(request: LoginRequest, response: Response) -> UserOut:
    row = db.get_user_by_email(request.email)
    if row is None:
        raise HTTPException(status_code=401, detail="Nie znaleziono konta o podanym adresie e-mail.")
    if not auth.verify_password(request.password, row["password_hash"]):
        raise HTTPException(status_code=401, detail="Nieprawidłowe hasło.")
    token = auth.create_session_for_user(row["id"])
    response.set_cookie(auth.SESSION_COOKIE, token, httponly=True, samesite="lax", max_age=int(auth.SESSION_TTL.total_seconds()))
    return UserOut(id=row["id"], email=row["email"])


@app.post("/api/auth/logout")
def logout(response: Response, session_token: str | None = Cookie(default=None)) -> dict[str, str]:
    if session_token:
        db.delete_session(session_token)
    response.delete_cookie(auth.SESSION_COOKIE)
    return {"status": "ok"}


@app.get("/api/auth/me", response_model=UserOut)
def me(current_user: UserOut = Depends(get_current_user)) -> UserOut:
    return current_user


@app.post("/api/fetch")
async def fetch(request: FetchRequest) -> dict:
    try:
        collected = await fetch_bzp(request.date_from, request.date_to, request.notice_type, request.page_size)
        if request.include_restricted_sources:
            collected.extend(await fetch_restricted_sources())
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"BZP API request failed: {exc}") from exc # This is a too generic exception, as it doesn't tell if fetch_bzp() failed or fetch_restricted_sources() failed. But for now, we can keep it simple and just return a 502 error if either of them fails. In the future, we can improve this by returning a more specific error message based on which function failed.
    if request.active_only:
        collected = keep_active(collected)
    db.upsert_records(deduplicate(collected))
    records = keep_active(db.get_all_records())
    save_outputs(records)
    return {"statistics": log_statistics(records), "records": records}

@app.get("/api/tenders")
def tenders(q: str = Query(default="")) -> list[TenderRecord]:
    records = keep_active(db.get_all_records())
    term = q.casefold().strip()
    if not term:
        return records
    return [record for record in records if term in " ".join(filter(None, [record.title, record.contracting_authority_name, record.city, record.cpv_code])).casefold()]


@app.get("/api/statistics")
def get_statistics() -> dict:
    return statistics(keep_active(db.get_all_records()))


@app.get("/")
def root() -> dict[str, str]:
    return {"message": "Tender Search API — visit the React app on http://localhost:5173"}