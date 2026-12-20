"""Parameterized tenant-scoped reads and role-checked writes."""

from collections.abc import Mapping
from typing import Any
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.auth.authorization import (
    AccessDenied,
    require_active_account,
    require_roles,
)
from app.auth.identity import Account, load_existing_account


def _account(
    connection: Connection,
    claims: Mapping[str, Any],
) -> Account:
    return load_existing_account(connection, claims)


def _active_account(
    connection: Connection,
    claims: Mapping[str, Any],
) -> Account:
    return require_active_account(_account(connection, claims))


def _scope_conditions(
    account: Account,
    table_alias: str,
    organization_id: str | None,
    team_id: str | None,
) -> tuple[list[str], dict[str, Any]]:
    conditions = ["TRUE"]
    parameters: dict[str, Any] = {}
    if account.role != "admin":
        if account.organization_id is None or account.team_id is None:
            raise AccessDenied("This account has no assigned team scope.")
        conditions.extend(
            [
                f"{table_alias}.organization_id = :scope_organization_id",
                f"{table_alias}.team_id = :scope_team_id",
            ]
        )
        parameters["scope_organization_id"] = account.organization_id
        parameters["scope_team_id"] = account.team_id
    if organization_id is not None:
        conditions.append(f"{table_alias}.organization_id = :requested_organization_id")
        parameters["requested_organization_id"] = organization_id
    if team_id is not None:
        conditions.append(f"{table_alias}.team_id = :requested_team_id")
        parameters["requested_team_id"] = team_id
    return conditions, parameters


def _fetch_rows(connection: Connection, statement: str, parameters: dict) -> list[dict]:
    return [
        dict(row)
        for row in connection.execute(text(statement), parameters).mappings().all()
    ]


def list_processed_metrics(
    connection: Connection,
    claims: Mapping[str, Any],
    *,
    organization_id: str | None = None,
    team_id: str | None = None,
    source_id: str | None = None,
    assigned_user_id: str | None = None,
) -> list[dict]:
    """Return admin-global, manager-team, or member-self-assigned metric details."""
    account = _active_account(connection, claims)
    conditions, parameters = _scope_conditions(
        account, "metric", organization_id, team_id
    )
    if account.role == "member":
        conditions.append("source.assigned_user_id = :principal_user_id")
        parameters["principal_user_id"] = account.id
    if source_id is not None:
        conditions.append("metric.source_id = :requested_source_id")
        parameters["requested_source_id"] = source_id
    if assigned_user_id is not None:
        conditions.append("source.assigned_user_id = :requested_assigned_user_id")
        parameters["requested_assigned_user_id"] = assigned_user_id

    return _fetch_rows(
        connection,
        f"""
        SELECT metric.id, metric.organization_id, metric.team_id,
               metric.source_id, source.display_name AS source_name,
               metric.metric_name, metric.metric_value, metric.metric_unit,
               metric.observed_at, metric.dimensions, source.provider_id,
               run.finished_at AS successful_collection_at
        FROM processed_metrics AS metric
        JOIN tracked_sources AS source
          ON source.id = metric.source_id
         AND source.organization_id = metric.organization_id
         AND source.team_id = metric.team_id
        JOIN raw_data AS raw ON raw.id = metric.raw_data_id
        LEFT JOIN collection_runs AS run
          ON run.id = raw.collection_run_id AND run.status = 'succeeded'
        WHERE {' AND '.join(conditions)}
        ORDER BY metric.observed_at DESC, metric.metric_name
        """,
        parameters,
    )


def list_team_aggregates(
    connection: Connection,
    claims: Mapping[str, Any],
    *,
    organization_id: str | None = None,
    team_id: str | None = None,
) -> list[dict]:
    """Return anonymized team totals; member filters cannot widen their scope."""
    account = _active_account(connection, claims)
    conditions, parameters = _scope_conditions(
        account, "metric", organization_id, team_id
    )
    if account.role == "admin":
        dimensions = "metric.organization_id, metric.team_id, "
        groups = "metric.organization_id, metric.team_id, "
    else:
        dimensions = ""
        groups = ""

    return _fetch_rows(
        connection,
        f"""
        WITH ranked_metrics AS (
            SELECT metric.organization_id, metric.team_id, metric.source_id,
                   metric.metric_name, metric.metric_unit, metric.metric_value,
                   metric.observed_at, metric.dimensions,
                   ROW_NUMBER() OVER (
                       PARTITION BY metric.organization_id, metric.team_id,
                                    metric.source_id, metric.metric_name
                       ORDER BY metric.observed_at DESC, metric.created_at DESC,
                                metric.id DESC
                   ) AS metric_rank
            FROM processed_metrics AS metric
            WHERE {' AND '.join(conditions)}
        )
        SELECT {dimensions}metric.metric_name, metric.metric_unit,
               SUM(metric.metric_value) AS metric_total,
               COUNT(*) AS observations, MAX(metric.observed_at) AS latest_observed_at,
               BOOL_OR(metric.dimensions ->> 'synthetic' = 'true')
                   IS TRUE AS includes_synthetic,
               MIN(metric.observed_at) AS oldest_observed_at
        FROM ranked_metrics AS metric
        WHERE metric.metric_rank = 1
        GROUP BY {groups}metric.metric_name, metric.metric_unit
        ORDER BY metric.metric_name, metric.metric_unit
        """,
        parameters,
    )


def list_raw_records(
    connection: Connection,
    claims: Mapping[str, Any],
    *,
    organization_id: str | None = None,
    team_id: str | None = None,
    source_id: str | None = None,
) -> list[dict]:
    """Raw provider payload access is restricted to Admin accounts."""
    account = require_roles(_account(connection, claims), "admin")
    conditions, parameters = _scope_conditions(
        account, "raw", organization_id, team_id
    )
    if source_id is not None:
        conditions.append("raw.source_id = :requested_source_id")
        parameters["requested_source_id"] = source_id
    return _fetch_rows(
        connection,
        f"""
        SELECT raw.id, raw.organization_id, raw.team_id, raw.source_id,
               raw.provider_id, raw.collection_run_id, raw.payload,
               raw.collected_at, raw.payload_expired_at
        FROM raw_data AS raw
        WHERE {' AND '.join(conditions)}
        ORDER BY raw.collected_at DESC
        """,
        parameters,
    )


def list_tracked_sources(
    connection: Connection,
    claims: Mapping[str, Any],
    *,
    organization_id: str | None = None,
    team_id: str | None = None,
) -> list[dict]:
    """Members see only their assigned sources; managers see their team."""
    account = _active_account(connection, claims)
    conditions, parameters = _scope_conditions(
        account, "source", organization_id, team_id
    )
    if account.role == "member":
        conditions.append("source.assigned_user_id = :principal_user_id")
        parameters["principal_user_id"] = account.id
    return _fetch_rows(
        connection,
        f"""
        SELECT source.id, source.organization_id, source.team_id,
               source.provider_id, source.source_type, source.external_id,
               source.display_name, source.assigned_user_id, source.is_active
        FROM tracked_sources AS source
        WHERE {' AND '.join(conditions)}
        ORDER BY source.display_name
        """,
        parameters,
    )


def list_users(
    connection: Connection,
    claims: Mapping[str, Any],
) -> list[dict]:
    """Admin sees all users; Manager sees ordinary members in the owned team."""
    account = require_roles(_account(connection, claims), "admin", "manager")
    if account.role == "admin":
        conditions = "TRUE"
        parameters: dict[str, Any] = {}
    else:
        if account.organization_id is None or account.team_id is None:
            raise AccessDenied("This manager has no assigned team scope.")
        conditions = (
            "organization_id = :organization_id AND team_id = :team_id "
            "AND role = 'member' AND status IN ('active', 'inactive')"
        )
        parameters = {
            "organization_id": account.organization_id,
            "team_id": account.team_id,
        }
    return _fetch_rows(
        connection,
        f"""
        SELECT id, organization_id, team_id, full_name, email, role, status
        FROM users
        WHERE {conditions}
        ORDER BY organization_id, team_id, full_name
        """,
        parameters,
    )


def list_collection_runs(
    connection: Connection,
    claims: Mapping[str, Any],
    *,
    organization_id: str | None = None,
    team_id: str | None = None,
) -> list[dict]:
    """Admin sees global run status; Manager sees only its team's runs."""
    account = require_roles(_account(connection, claims), "admin", "manager")
    conditions, parameters = _scope_conditions(
        account, "run", organization_id, team_id
    )
    return _fetch_rows(
        connection,
        f"""
        SELECT run.id, run.organization_id, run.team_id, run.provider_id,
               run.status, run.started_at, run.finished_at,
               run.records_collected, run.error_message
        FROM collection_runs AS run
        WHERE {' AND '.join(conditions)}
        ORDER BY run.started_at DESC
        """,
        parameters,
    )


def list_organizations(
    connection: Connection,
    claims: Mapping[str, Any],
) -> list[dict]:
    require_roles(_account(connection, claims), "admin")
    return _fetch_rows(
        connection,
        "SELECT id, name FROM organizations ORDER BY name",
        {},
    )


def list_teams(
    connection: Connection,
    claims: Mapping[str, Any],
    *,
    organization_id: str | None = None,
) -> list[dict]:
    account = require_roles(_account(connection, claims), "admin", "manager")
    conditions = ["TRUE"]
    parameters: dict[str, Any] = {}
    if account.role == "manager":
        if account.organization_id is None or account.team_id is None:
            raise AccessDenied("This manager has no assigned team scope.")
        conditions.extend(
            ["team.organization_id = :scope_organization_id", "team.id = :scope_team_id"]
        )
        parameters["scope_organization_id"] = account.organization_id
        parameters["scope_team_id"] = account.team_id
    if organization_id is not None:
        conditions.append("team.organization_id = :requested_organization_id")
        parameters["requested_organization_id"] = organization_id
    return _fetch_rows(
        connection,
        f"""
        SELECT team.id, team.organization_id, team.name, team.slug
        FROM teams AS team
        WHERE {' AND '.join(conditions)}
        ORDER BY team.organization_id, team.name
        """,
        parameters,
    )


def create_organization(
    connection: Connection,
    claims: Mapping[str, Any],
    *,
    organization_id: str,
    name: str,
) -> None:
    require_roles(_account(connection, claims), "admin")
    connection.execute(
        text("INSERT INTO organizations (id, name) VALUES (:id, :name)"),
        {"id": organization_id, "name": name},
    )


def create_team(
    connection: Connection,
    claims: Mapping[str, Any],
    *,
    team_id: str,
    organization_id: str,
    name: str,
    slug: str,
) -> None:
    require_roles(_account(connection, claims), "admin")
    connection.execute(
        text(
            """
            INSERT INTO teams (id, organization_id, name, slug)
            VALUES (:id, :organization_id, :name, :slug)
            """
        ),
        {
            "id": team_id,
            "organization_id": organization_id,
            "name": name,
            "slug": slug,
        },
    )


def assign_user_role(
    connection: Connection,
    claims: Mapping[str, Any],
    *,
    user_id: str,
    role: str,
    organization_id: str | None = None,
    team_id: str | None = None,
) -> None:
    """Only Admin may set roles or assign a tenant scope."""
    require_roles(_account(connection, claims), "admin")
    if role not in {"admin", "manager", "member"}:
        raise ValueError("role must be admin, manager, or member.")
    if role == "admin":
        if organization_id is not None or team_id is not None:
            raise ValueError("Admin accounts must not have tenant scope.")
    elif not organization_id or not team_id:
        raise ValueError("Manager and Member accounts require an organisation and team.")

    result = connection.execute(
        text(
            """
            UPDATE users
            SET role = :role, organization_id = :organization_id,
                team_id = :team_id, status = 'active'
            WHERE id = :user_id
            """
        ),
        {
            "user_id": user_id,
            "role": role,
            "organization_id": organization_id,
            "team_id": team_id,
        },
    )
    if result.rowcount != 1:
        raise LookupError("User account was not found.")


def set_member_status(
    connection: Connection,
    claims: Mapping[str, Any],
    *,
    user_id: str,
    status: str,
) -> None:
    """Admin or owning Manager may activate/deactivate an ordinary Member."""
    account = require_roles(_account(connection, claims), "admin", "manager")
    if status not in {"active", "inactive"}:
        raise ValueError("Member status must be active or inactive.")
    target = connection.execute(
        text(
            """
            SELECT organization_id, team_id, role
            FROM users WHERE id = :user_id FOR UPDATE
            """
        ),
        {"user_id": user_id},
    ).mappings().one_or_none()
    if target is None or target["role"] != "member":
        raise AccessDenied("Only ordinary Member accounts can be managed here.")
    if account.role == "manager" and (
        target["organization_id"] != account.organization_id
        or target["team_id"] != account.team_id
    ):
        raise AccessDenied("The requested Member is outside your team.")
    connection.execute(
        text("UPDATE users SET status = :status WHERE id = :user_id"),
        {"status": status, "user_id": user_id},
    )


def create_tracked_source(
    connection: Connection,
    claims: Mapping[str, Any],
    *,
    provider_id: str,
    source_type: str,
    external_id: str,
    display_name: str,
    organization_id: str | None = None,
    team_id: str | None = None,
    assigned_user_id: str | None = None,
    source_url: str | None = None,
) -> str:
    """Admin or Manager may create a source only in an authorized team."""
    account = require_roles(_account(connection, claims), "admin", "manager")
    if account.role == "manager":
        if (
            organization_id is not None
            and organization_id != account.organization_id
        ) or (team_id is not None and team_id != account.team_id):
            raise AccessDenied("Managers cannot create sources outside their team.")
        organization_id = account.organization_id
        team_id = account.team_id
    if not organization_id or not team_id:
        raise ValueError("A source must belong to an organisation and team.")

    if assigned_user_id is not None:
        assigned_member = connection.execute(
            text(
                """
                SELECT id FROM users
                WHERE id = :user_id AND organization_id = :organization_id
                  AND team_id = :team_id AND role = 'member' AND status = 'active'
                """
            ),
            {
                "user_id": assigned_user_id,
                "organization_id": organization_id,
                "team_id": team_id,
            },
        ).scalar_one_or_none()
        if assigned_member is None:
            raise AccessDenied("A source can only be assigned to an active team Member.")

    source_id = str(uuid4())
    connection.execute(
        text(
            """
            INSERT INTO tracked_sources (
                id, organization_id, team_id, assigned_user_id, provider_id,
                source_type, external_id, display_name, source_url
            )
            VALUES (
                :id, :organization_id, :team_id, :assigned_user_id, :provider_id,
                :source_type, :external_id, :display_name, :source_url
            )
            """
        ),
        {
            "id": source_id,
            "organization_id": organization_id,
            "team_id": team_id,
            "assigned_user_id": assigned_user_id,
            "provider_id": provider_id,
            "source_type": source_type,
            "external_id": external_id,
            "display_name": display_name,
            "source_url": source_url,
        },
    )
    return source_id


def set_tracked_source_active(
    connection: Connection,
    claims: Mapping[str, Any],
    *,
    source_id: str,
    is_active: bool,
) -> None:
    """Admin or owning Manager may enable/disable a tracked source."""
    account = require_roles(_account(connection, claims), "admin", "manager")
    if not isinstance(is_active, bool):
        raise ValueError("is_active must be a boolean.")
    conditions = ["id = :source_id"]
    parameters: dict[str, Any] = {
        "source_id": source_id,
        "is_active": is_active,
    }
    if account.role == "manager":
        if account.organization_id is None or account.team_id is None:
            raise AccessDenied("This manager has no assigned team scope.")
        conditions.extend(
            ["organization_id = :organization_id", "team_id = :team_id"]
        )
        parameters["organization_id"] = account.organization_id
        parameters["team_id"] = account.team_id
    result = connection.execute(
        text(
            f"""
            UPDATE tracked_sources
            SET is_active = :is_active
            WHERE {' AND '.join(conditions)}
            """
        ),
        parameters,
    )
    if result.rowcount != 1:
        raise AccessDenied("The requested source is outside your scope or unavailable.")
