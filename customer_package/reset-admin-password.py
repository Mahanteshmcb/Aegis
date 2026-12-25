from __future__ import annotations

import argparse
import base64
import os
import sys
from binascii import Error as Base64Error
from datetime import datetime
from getpass import getpass
from time import sleep
from urllib.parse import quote, quote_plus


def decode_launcher_request(encoded: bytes) -> tuple[str, str, str]:
    try:
        payload = base64.b64decode(encoded, validate=True).decode("utf-8")
    except (Base64Error, UnicodeDecodeError) as exc:
        raise ValueError("The recovery form sent invalid input.") from exc

    fields = payload.split("\n")
    if len(fields) != 3 or any("\r" in field for field in fields):
        raise ValueError("The recovery form sent invalid input.")
    email, password, confirmation = fields
    if not email.strip():
        raise ValueError("Enter the administrator email used to sign in.")
    return email.strip(), password, confirmation


def read_launcher_request() -> tuple[str, str, str]:
    encoded = sys.stdin.buffer.readline(2048)
    if not encoded.endswith(b"\n") or sys.stdin.buffer.read(1):
        raise ValueError("The recovery form sent invalid input.")
    return decode_launcher_request(encoded[:-1].removesuffix(b"\r"))


def validate_password(password: str, confirmation: str) -> None:
    if password != confirmation:
        raise ValueError("The passwords did not match. No changes were made.")
    if len(password) < 16 or len(password.encode("utf-8")) > 72:
        raise ValueError("Use at least 16 characters and no more than 72 UTF-8 bytes. No changes were made.")


def safe_database_error(error: Exception, database_url: str) -> str:
    from sqlalchemy.engine import make_url

    original = getattr(error, "orig", error)
    message = str(original)
    password = make_url(database_url).password
    if password:
        for secret in {password, quote(password, safe=""), quote_plus(password)}:
            message = message.replace(secret, "[redacted]")
    return f"{type(error).__name__}: {message}"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stdin-base64", action="store_true")
    args = parser.parse_args()

    import bcrypt
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url
    from sqlalchemy.exc import OperationalError, SQLAlchemyError

    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        print("DATABASE_URL is missing from the Compose backend environment.", file=sys.stderr)
        return 1

    database_url_config = make_url(database_url)
    if database_url_config.get_backend_name() != "postgresql":
        print(
            "The recovery utility requires the package PostgreSQL database, but Compose resolved "
            f"DATABASE_URL to {database_url_config.get_backend_name()}. A host-shell DATABASE_URL "
            "may be overriding .env.customer; rerun reset-admin-password.ps1 from the package folder.",
            file=sys.stderr,
        )
        return 1

    engine = create_engine(database_url, hide_parameters=True)
    query = text(
        "SELECT id, email, role, hashed_password FROM users "
        "WHERE role IN ('admin', 'superadmin') ORDER BY email"
    )
    administrators = None
    for attempt in range(1, 4):
        try:
            with engine.connect() as connection:
                administrators = connection.execute(query).mappings().all()
            break
        except OperationalError as error:
            if attempt == 3:
                print(
                    "Could not read administrator accounts after three attempts. "
                    f"No changes were made. {safe_database_error(error, database_url)}",
                    file=sys.stderr,
                )
                return 1
            print(f"Database connection not ready; retrying ({attempt}/3).")
            sleep(attempt * 2)
        except SQLAlchemyError as error:
            print(
                "Could not read administrator accounts. "
                f"No changes were made. {safe_database_error(error, database_url)}",
                file=sys.stderr,
            )
            return 1

    if not administrators:
        print("No administrator accounts were found. No changes were made.", file=sys.stderr)
        return 1

    print("Administrator accounts:")
    for administrator in administrators:
        print(f"  {administrator['email']} ({administrator['role']})")
    if args.stdin_base64:
        try:
            email, password, confirmation = read_launcher_request()
        except ValueError as error:
            print(f"{error} No changes were made.", file=sys.stderr)
            return 1
    else:
        email = input("Enter the exact administrator email to recover: ").strip()

    matches = [administrator for administrator in administrators if administrator["email"].casefold() == email.casefold()]
    if len(matches) != 1:
        print("That email did not identify exactly one administrator. No changes were made.", file=sys.stderr)
        return 1

    administrator = matches[0]
    try:
        is_default_password = bcrypt.checkpw(
            b"admin1234",
            administrator["hashed_password"].encode("ascii"),
        )
    except (ValueError, TypeError):
        is_default_password = False
    if not is_default_password:
        print(
            "This account does not have the development default password that caused startup to fail. "
            "No changes were made.",
            file=sys.stderr,
        )
        return 1

    if not args.stdin_base64:
        password = getpass("New password (16+ characters; a short passphrase is easier to remember): ")
        confirmation = getpass("Confirm new password: ")

    try:
        validate_password(password, confirmation)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 1

    new_hash = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("ascii")
    try:
        with engine.begin() as connection:
            result = connection.execute(
                text(
                    "UPDATE users SET hashed_password = :new_hash, updated_at = :updated_at "
                    "WHERE id = :user_id AND hashed_password = :old_hash"
                ),
                {
                    "new_hash": new_hash,
                    "updated_at": datetime.utcnow(),
                    "user_id": administrator["id"],
                    "old_hash": administrator["hashed_password"],
                },
            )
            if result.rowcount != 1:
                print(
                    "The administrator record changed while recovery was running. "
                    "No password was updated; run the utility again.",
                    file=sys.stderr,
                )
                return 1
    except SQLAlchemyError as error:
        print(
            f"Could not update the administrator password ({type(error).__name__}). "
            "The transaction was rolled back.",
            file=sys.stderr,
        )
        return 1
    finally:
        engine.dispose()

    print(f"Password updated for {administrator['email']}. No other account or application data was changed.")
    print("Next, choose Install / Update in Aegis Workstation to restart Aegis. Keep the new password private.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
