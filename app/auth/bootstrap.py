"""One-time, database-operator-controlled bootstrap of the first Admin."""

import argparse
import json

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import SQLAlchemyError

from app.db import create_database_engine


BOOTSTRAP_LOCK_KEY = 7359213506123


def bootstrap_first_admin(
    connection: Connection,
    *,
    user_id: str,
    confirm: bool,
) -> None:
    """Promote one Google-provisioned pending account if no Admin exists."""
    if not confirm:
        raise ValueError("Explicit confirmation is required.")
    if not user_id:
        raise ValueError("A pending account ID is required.")

    connection.execute(
        text("SELECT pg_advisory_xact_lock(:lock_key)"),
        {"lock_key": BOOTSTRAP_LOCK_KEY},
    )
    admin_exists = connection.execute(
        text(
            "SELECT EXISTS (SELECT 1 FROM users "
            "WHERE role = 'admin' AND status = 'active')"
        )
    ).scalar_one()
    if admin_exists:
        raise ValueError("An active Admin already exists; bootstrap is one-time.")

    candidate = connection.execute(
        text(
            """
            SELECT id FROM users
            WHERE id = :user_id AND status = 'pending'
              AND role IS NULL AND organization_id IS NULL AND team_id IS NULL
            FOR UPDATE
            """
        ),
        {"user_id": user_id},
    ).scalar_one_or_none()
    if candidate is None:
        raise LookupError("The selected account is not an unscoped pending user.")

    connection.execute(
        text(
            """
            UPDATE users
            SET role = 'admin', status = 'active'
            WHERE id = :user_id
            """
        ),
        {"user_id": user_id},
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Promote one already Google-authenticated pending account to Admin."
    )
    parser.add_argument("--user-id", required=True, help="ID of the pending account")
    parser.add_argument(
        "--confirm",
        action="store_true",
        help="Confirm this one-time privileged bootstrap operation",
    )
    arguments = parser.parse_args()

    engine: Engine | None = None
    try:
        engine = create_database_engine()
        with engine.begin() as connection:
            bootstrap_first_admin(
                connection,
                user_id=arguments.user_id,
                confirm=arguments.confirm,
            )
        print(json.dumps({"status": "succeeded", "bootstrapped_user_id": arguments.user_id}))
        return 0
    except ValueError:
        print(json.dumps({"status": "failed", "error_category": "confirmation_or_admin_exists"}))
        return 1
    except LookupError:
        print(json.dumps({"status": "failed", "error_category": "pending_account_not_found"}))
        return 1
    except (RuntimeError, SQLAlchemyError):
        print(json.dumps({"status": "failed", "error_category": "database_or_configuration"}))
        return 1
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
