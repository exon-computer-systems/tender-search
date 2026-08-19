"""Admin CLI for managing sales-team accounts.

Run locally by an administrator — this module is never exposed over HTTP.
Usage:
    python -m backend.manage_users create jan.kowalski@firma.pl
    python -m backend.manage_users list
    python -m backend.manage_users deactivate jan.kowalski@firma.pl
    python -m backend.manage_users activate jan.kowalski@firma.pl
    python -m backend.manage_users reset-password jan.kowalski@firma.pl
"""
from __future__ import annotations

import argparse
import secrets
import sys

from . import auth, db


def _generate_temp_password() -> str:
    return secrets.token_urlsafe(9)


def cmd_create(email: str) -> None:
    if db.get_user_by_email(email, active_only=False) is not None:
        print(f"Konto {email} już istnieje.", file=sys.stderr)
        raise SystemExit(1)
    temp_password = _generate_temp_password()
    db.create_user(email, auth.hash_password(temp_password), must_change_password=True)
    print(f"Utworzono konto {email}.")
    print(f"Tymczasowe hasło (przekaż użytkownikowi bezpiecznym kanałem, np. osobiście lub Slack DM): {temp_password}")


def cmd_list() -> None:
    for row in db.list_users():
        status = "aktywne" if row["is_active"] else "wyłączone"
        pending = " (wymagana zmiana hasła)" if row["must_change_password"] else ""
        print(f"{row['id']:>4}  {row['email']:<40} {status}{pending}")


def cmd_deactivate(email: str) -> None:
    if not db.set_user_active(email, is_active=False):
        print(f"Nie znaleziono konta {email}.", file=sys.stderr)
        raise SystemExit(1)
    print(f"Konto {email} zostało wyłączone.")


def cmd_activate(email: str) -> None:
    if not db.set_user_active(email, is_active=True):
        print(f"Nie znaleziono konta {email}.", file=sys.stderr)
        raise SystemExit(1)
    print(f"Konto {email} zostało włączone.")


def cmd_reset_password(email: str) -> None:
    if db.get_user_by_email(email, active_only=False) is None:
        print(f"Nie znaleziono konta {email}.", file=sys.stderr)
        raise SystemExit(1)
    temp_password = _generate_temp_password()
    db.set_user_password(email, auth.hash_password(temp_password), must_change_password=True)
    print(f"Nowe tymczasowe hasło dla {email}: {temp_password}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Zarządzanie kontami handlowców.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    create_parser = subparsers.add_parser("create", help="Utwórz nowe konto z tymczasowym hasłem.")
    create_parser.add_argument("email")

    subparsers.add_parser("list", help="Wypisz wszystkie konta.")

    deactivate_parser = subparsers.add_parser("deactivate", help="Wyłącz konto.")
    deactivate_parser.add_argument("email")

    activate_parser = subparsers.add_parser("activate", help="Włącz ponownie konto.")
    activate_parser.add_argument("email")

    reset_parser = subparsers.add_parser("reset-password", help="Wygeneruj nowe tymczasowe hasło.")
    reset_parser.add_argument("email")

    args = parser.parse_args()
    db.init_db()

    if args.command == "create":
        cmd_create(args.email)
    elif args.command == "list":
        cmd_list()
    elif args.command == "deactivate":
        cmd_deactivate(args.email)
    elif args.command == "activate":
        cmd_activate(args.email)
    elif args.command == "reset-password":
        cmd_reset_password(args.email)


if __name__ == "__main__":
    main()
