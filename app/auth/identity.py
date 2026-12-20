"""Google OIDC claim validation and pending-account provisioning."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError


GOOGLE_ISSUER = "https://accounts.google.com"
EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")

FIND_ACCOUNT = text(
    """
    SELECT id, organization_id, team_id, full_name, email, role, status
    FROM users
    WHERE oidc_subject = :subject
    """
)


class IdentityError(ValueError):
    """The authenticated identity claims are invalid or cannot be provisioned."""


class IdentityConflict(IdentityError):
    """A verified email is already attached to another OIDC subject."""


@dataclass(frozen=True)
class GoogleIdentity:
    issuer: str
    subject: str
    email: str
    full_name: str


@dataclass(frozen=True)
class Account:
    id: str
    organization_id: str | None
    team_id: str | None
    full_name: str
    email: str
    role: str | None
    status: str


def _integer_claim(claims: Mapping[str, Any], name: str) -> int:
    value = claims.get(name)
    if isinstance(value, bool) or not isinstance(value, int):
        raise IdentityError(f"Google identity claim '{name}' is invalid.")
    return value


def validate_google_identity(
    claims: Mapping[str, Any],
    *,
    now: datetime | None = None,
) -> GoogleIdentity:
    """Validate the trusted Streamlit OIDC claims before any database access."""
    if not isinstance(claims, Mapping):
        raise IdentityError("Google identity claims are unavailable.")

    issuer = claims.get("iss")
    subject = claims.get("sub")
    email = claims.get("email")
    if issuer != GOOGLE_ISSUER:
        raise IdentityError("Only the configured Google OIDC issuer is accepted.")
    if not isinstance(subject, str) or not subject or subject.strip() != subject:
        raise IdentityError("Google identity subject is invalid.")
    if (
        not isinstance(email, str)
        or not EMAIL_PATTERN.fullmatch(email.strip())
        or claims.get("email_verified") is not True
    ):
        raise IdentityError("A verified Google email address is required.")

    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None or current_time.utcoffset() is None:
        raise ValueError("now must be timezone-aware.")
    now_epoch = current_time.timestamp()
    issued_at = _integer_claim(claims, "iat")
    expires_at = _integer_claim(claims, "exp")
    if expires_at <= now_epoch or issued_at > now_epoch + 60 or expires_at <= issued_at:
        raise IdentityError("Google identity token is expired or not yet valid.")

    name = claims.get("name")
    if name is not None and not isinstance(name, str):
        raise IdentityError("Google identity name is invalid.")
    full_name = name.strip() if isinstance(name, str) else ""
    if not full_name:
        full_name = email.strip()

    return GoogleIdentity(
        issuer=GOOGLE_ISSUER,
        subject=subject,
        email=email.strip().lower(),
        full_name=full_name,
    )


def _account_from_row(row: Mapping[str, Any]) -> Account:
    return Account(
        id=row["id"],
        organization_id=row["organization_id"],
        team_id=row["team_id"],
        full_name=row["full_name"],
        email=row["email"],
        role=row["role"],
        status=row["status"],
    )


def find_account(
    connection: Connection,
    identity: GoogleIdentity,
) -> Account | None:
    row = connection.execute(
        FIND_ACCOUNT, {"subject": identity.subject}
    ).mappings().one_or_none()
    return _account_from_row(row) if row is not None else None


def provision_or_load_account(
    connection: Connection,
    claims: Mapping[str, Any],
    *,
    now: datetime | None = None,
) -> Account:
    """Load a known Google identity or create a no-scope pending account."""
    identity = validate_google_identity(claims, now=now)
    account = find_account(connection, identity)
    if account is not None:
        return account

    email_owner = connection.execute(
        text("SELECT id FROM users WHERE email = :email"),
        {"email": identity.email},
    ).scalar_one_or_none()
    if email_owner is not None:
        raise IdentityConflict(
            "This verified email is already linked to a different Google identity."
        )

    try:
        connection.execute(
            text(
                """
                INSERT INTO users (
                    id, full_name, email, oidc_subject, role, status
                )
                VALUES (
                    :id, :full_name, :email, :subject, NULL, 'pending'
                )
                ON CONFLICT (oidc_subject) DO NOTHING
                """
            ),
            {
                "id": str(uuid4()),
                "full_name": identity.full_name,
                "email": identity.email,
                "subject": identity.subject,
            },
        )
    except IntegrityError:
        raise IdentityConflict(
            "This verified email is already linked to a different Google identity."
        ) from None

    account = find_account(connection, identity)
    if account is None:
        raise IdentityError("Google identity account could not be loaded.")
    return account


def load_existing_account(
    connection: Connection,
    claims: Mapping[str, Any],
    *,
    now: datetime | None = None,
) -> Account:
    """Resolve current authorization data from PostgreSQL, never the session."""
    identity = validate_google_identity(claims, now=now)
    account = find_account(connection, identity)
    if account is None:
        raise IdentityError("Google account has not been provisioned.")
    return account
