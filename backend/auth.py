"""Password hashing, session tokens, and the current-user dependency."""
from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

from fastapi import Cookie, HTTPException
from pydantic import BaseModel

from . import db

SESSION_COOKIE = "session_token"
SESSION_TTL = timedelta(days=7)
_PBKDF2_ITERATIONS = 260_000


class LoginRequest(BaseModel):
    email: str
    password: str


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str


class UserOut(BaseModel):
    id: int
    email: str
    must_change_password: bool = False


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    derived = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _PBKDF2_ITERATIONS)
    return f"{_PBKDF2_ITERATIONS}${salt.hex()}${derived.hex()}"


def verify_password(password: str, stored: str) -> bool:
    iterations_str, salt_hex, hash_hex = stored.split("$")
    salt = bytes.fromhex(salt_hex)
    expected = bytes.fromhex(hash_hex)
    derived = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(iterations_str))
    return hmac.compare_digest(derived, expected)


def new_session_expiry() -> str:
    return (datetime.now(UTC) + SESSION_TTL).strftime("%Y-%m-%dT%H:%M:%SZ")


def create_session_for_user(user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    db.create_session(token, user_id, new_session_expiry())
    return token


def get_current_user(session_token: str | None = Cookie(default=None)) -> UserOut:
    if not session_token:
        raise HTTPException(status_code=401, detail="Nie jesteś zalogowany.")
    row = db.get_session_user(session_token)
    if row is None:
        raise HTTPException(status_code=401, detail="Sesja nieprawidłowa lub wygasła.")
    return UserOut(id=row["id"], email=row["email"], must_change_password=bool(row["must_change_password"]))
