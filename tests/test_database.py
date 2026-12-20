"""Database configuration tests and optional PostgreSQL integration checks."""

import os
import re
import uuid
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine, make_url
from sqlalchemy.exc import IntegrityError

from app import collect
from app.auth.authorization import AccessDenied
from app.auth.bootstrap import bootstrap_first_admin
from app.auth.data_access import (
    assign_user_role,
    create_organization,
    create_team,
    create_tracked_source,
    list_collection_runs,
    list_organizations,
    list_processed_metrics,
    list_raw_records,
    list_team_aggregates,
    list_teams,
    list_tracked_sources,
    list_users,
    set_member_status,
    set_tracked_source_active,
)
from app.collectors.http import ProviderHTTPError
from app.db import create_database_engine
from app.processing.common import ProcessedMetric
from app.storage import store_processed_metrics
from app.auth.identity import (
    GOOGLE_ISSUER,
    IdentityConflict,
    IdentityError,
    load_existing_account,
    provision_or_load_account,
    validate_google_identity,
)
from app.auth.streamlit_adapter import verified_claims_from_streamlit_user


ROOT = Path(__file__).resolve().parents[1]


def test_engine_requires_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        create_database_engine()


def test_engine_uses_database_url_from_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # This unit test checks generic URL configuration only. PostgreSQL-specific
    # schema and behavior tests below always require a real PostgreSQL server.
    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")

    engine = create_database_engine()
    try:
        assert engine.url.database == ":memory:"
        assert engine.url.drivername == "sqlite"
    finally:
        engine.dispose()


def _split_sql_statements(script: str) -> list[str]:
    statements = []
    current = []
    quote: str | None = None
    index = 0

    while index < len(script):
        character = script[index]
        current.append(character)

        if quote is not None:
            if character == quote:
                if index + 1 < len(script) and script[index + 1] == quote:
                    index += 1
                    current.append(script[index])
                else:
                    quote = None
        elif character in {"'", '"'}:
            quote = character
        elif character == ";":
            statement = "".join(current[:-1]).strip()
            if statement:
                statements.append(statement)
            current = []

        index += 1

    trailing_statement = "".join(current).strip()
    if trailing_statement:
        statements.append(trailing_statement)
    return statements


def _execute_sql_file(connection: Connection, path: Path) -> None:
    for statement in _split_sql_statements(path.read_text(encoding="utf-8")):
        if statement.strip():
            connection.exec_driver_sql(statement)


def test_sql_script_splitter_keeps_quoted_semicolons() -> None:
    assert _split_sql_statements("SELECT 'one; two'; SELECT 3;") == [
        "SELECT 'one; two'",
        "SELECT 3",
    ]


@pytest.fixture(scope="module")
def postgres_database() -> Iterator[Engine]:
    database_url = os.environ.get("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set TEST_DATABASE_URL to an isolated PostgreSQL test database.")

    url = make_url(database_url)
    if not re.search(r"(^|[_-])test($|[_-])", (url.database or "").lower()):
        pytest.fail(
            "TEST_DATABASE_URL must point to a database with 'test' as a "
            "separate name component (for example team_data_hub_test)."
        )

    url = url.set(drivername="postgresql+psycopg")
    admin_engine = create_engine(url, pool_pre_ping=True)
    schema_name = f"team_data_hub_test_{uuid.uuid4().hex}"
    schema_created = False
    isolated_engine: Engine | None = None

    try:
        with admin_engine.begin() as connection:
            connection.exec_driver_sql(f'CREATE SCHEMA "{schema_name}"')
        schema_created = True

        isolated_engine = create_engine(
            url,
            connect_args={"options": f"-csearch_path={schema_name}"},
            pool_pre_ping=True,
        )
        with isolated_engine.begin() as connection:
            _execute_sql_file(connection, ROOT / "sql" / "001_schema.sql")
            _execute_sql_file(connection, ROOT / "sql" / "002_seed.sql")
            _execute_sql_file(connection, ROOT / "sql" / "003_inactive_users.sql")

        yield isolated_engine
    finally:
        if isolated_engine is not None:
            isolated_engine.dispose()
        if schema_created:
            with admin_engine.begin() as connection:
                connection.exec_driver_sql(
                    f'DROP SCHEMA IF EXISTS "{schema_name}" CASCADE'
                )
        admin_engine.dispose()


def test_seed_membership_roles_and_organization_join(postgres_database) -> None:
    with postgres_database.connect() as connection:
        roles = connection.execute(
            text(
                "SELECT role, count(*) FROM users "
                "WHERE status = 'active' GROUP BY role"
            )
        ).all()
        assert dict(roles) == {"admin": 1, "manager": 3, "member": 4}

        joined_users = connection.execute(
            text(
                """
                SELECT count(*)
                FROM users AS app_user
                JOIN teams AS team
                  ON team.id = app_user.team_id
                 AND team.organization_id = app_user.organization_id
                JOIN organizations AS organization
                  ON organization.id = team.organization_id
                """
            )
        ).scalar_one()
        assert joined_users == 7

        team_count = connection.execute(
            text("SELECT count(*) FROM teams")
        ).scalar_one()
        assert team_count == 3

        provider_count = connection.execute(
            text("SELECT count(*) FROM providers")
        ).scalar_one()
        assert provider_count == 3

        run_statuses = dict(
            connection.execute(
                text("SELECT status, count(*) FROM collection_runs GROUP BY status")
            ).all()
        )
        assert run_statuses == {"failed": 1, "succeeded": 2}


def test_member_scope_includes_team_sources_but_not_other_members(
    postgres_database,
) -> None:
    with postgres_database.connect() as connection:
        source_ids = connection.execute(
            text(
                """
                SELECT source.id
                FROM users AS member_user
                JOIN tracked_sources AS source
                  ON source.organization_id = member_user.organization_id
                 AND source.team_id = member_user.team_id
                 AND source.assigned_user_id = member_user.id
                WHERE member_user.id = :member_id
                  AND member_user.role = 'member'
                  AND member_user.status = 'active'
                ORDER BY source.id
                """
            ),
            {"member_id": "member-ava"},
        ).scalars().all()

    assert source_ids == ["source-north-repo-ava"]
    assert "source-north-repo-noah" not in source_ids
    assert "source-north-repo-team" not in source_ids


def test_first_login_pending_user_has_no_scope(postgres_database) -> None:
    with postgres_database.connect() as connection:
        pending = connection.execute(
            text(
                """
                SELECT status, role, organization_id, team_id
                FROM users WHERE id = 'pending-demo'
                """
            )
        ).one()

    assert tuple(pending) == ("pending", None, None, None)


def test_raw_data_traceability_and_metric_retry_constraint(
    postgres_database,
) -> None:
    with postgres_database.connect() as connection:
        traced_rows = connection.execute(
            text(
                """
                SELECT raw.id, raw.payload->>'synthetic', metric.metric_name
                FROM raw_data AS raw
                JOIN processed_metrics AS metric
                  ON metric.raw_data_id = raw.id
                 AND metric.organization_id = raw.organization_id
                 AND metric.team_id = raw.team_id
                 AND metric.source_id = raw.source_id
                """
            )
        ).all()
    assert len(traced_rows) == 2
    assert all(row[1] == "true" for row in traced_rows)

    duplicate_metric = text(
        """
        INSERT INTO processed_metrics (
            id, organization_id, team_id, source_id, raw_data_id,
            metric_name, metric_value, metric_unit, observed_at, dimensions
        )
        VALUES (
            'metric-retry-duplicate', 'northstar', 'northstar-platform',
            'source-north-repo-ava', 'raw-demo-github-ava',
            'repository_stars', 42, 'count', '2026-12-18 00:00:00+00',
            '{"synthetic": true}'::jsonb
        )
        """
    )
    with postgres_database.begin() as connection:
        with pytest.raises(IntegrityError):
            with connection.begin_nested():
                connection.execute(duplicate_metric)


def test_raw_response_storage_is_idempotent(postgres_database) -> None:
    from app.storage import store_raw_response

    collected_at = datetime(2026, 12, 18, 10, 0, 3, tzinfo=timezone.utc)
    with postgres_database.begin() as connection:
        first_id = store_raw_response(
            connection,
            organization_id="northstar",
            team_id="northstar-platform",
            source_id="source-north-repo-ava",
            provider_id="github-rest",
            collection_run_id="run-demo-github-ava",
            source_record_key="synthetic-repository-snapshot-2026-12-18",
            payload={"synthetic": True, "stars": 42},
            collected_at=collected_at,
        )
        retry_id = store_raw_response(
            connection,
            organization_id="northstar",
            team_id="northstar-platform",
            source_id="source-north-repo-ava",
            provider_id="github-rest",
            collection_run_id="run-demo-github-ava",
            source_record_key="synthetic-repository-snapshot-2026-12-18",
            payload={"synthetic": True, "stars": 99},
            collected_at=collected_at,
        )
        count = connection.execute(
            text(
                """
                SELECT count(*) FROM raw_data
                WHERE collection_run_id = 'run-demo-github-ava'
                  AND source_id = 'source-north-repo-ava'
                  AND source_record_key =
                      'synthetic-repository-snapshot-2026-12-18'
                """
            )
        ).scalar_one()

    assert first_id == "raw-demo-github-ava"
    assert retry_id == first_id
    assert count == 1


def test_database_rejects_cross_organization_team_membership(
    postgres_database,
) -> None:
    invalid_user = text(
        """
        INSERT INTO users (
            id, organization_id, team_id, full_name, email, oidc_subject, role,
            status
        )
        VALUES (
            'invalid-cross-org', 'northstar', 'cedar-platform',
            'Invalid User', 'invalid@example.test',
            'synthetic-google-sub-invalid-cross-org', 'member', 'active'
        )
        """
    )
    with postgres_database.begin() as connection:
        with pytest.raises(IntegrityError):
            with connection.begin_nested():
                connection.execute(invalid_user)


def test_database_rejects_source_assigned_to_another_team(
    postgres_database,
) -> None:
    invalid_source = text(
        """
        INSERT INTO tracked_sources (
            id, organization_id, team_id, assigned_user_id, provider_id,
            source_type, external_id, display_name
        )
        VALUES (
            'invalid-cross-team-source', 'northstar', 'northstar-platform',
            'member-lee', 'github-rest', 'repository',
            'example/invalid', 'Invalid cross-team source'
        )
        """
    )
    with postgres_database.begin() as connection:
        with pytest.raises(IntegrityError):
            with connection.begin_nested():
                connection.execute(invalid_source)


def test_raw_payload_expiry_preserves_traceability(postgres_database) -> None:
    from app.storage import expire_raw_payloads

    expiry_time = datetime(2027, 1, 18, tzinfo=timezone.utc)
    with postgres_database.begin() as connection:
        expired_count = expire_raw_payloads(connection, expired_at=expiry_time)
        assert expired_count == 2
        payloads = connection.execute(
            text("SELECT count(*) FROM raw_data WHERE payload IS NOT NULL")
        ).scalar_one()
        traced_metrics = connection.execute(
            text(
                """
                SELECT count(*)
                FROM processed_metrics AS metric
                JOIN raw_data AS raw ON raw.id = metric.raw_data_id
                WHERE raw.payload IS NULL
                  AND raw.payload_expired_at = :expired_at
                """
            ),
            {"expired_at": expiry_time},
        ).scalar_one()

    assert payloads == 0
    assert traced_metrics == 2


def test_processed_metric_retry_does_not_duplicate_or_overwrite(
    postgres_database,
) -> None:
    observed_at = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
    with postgres_database.begin() as connection:
        first_inserted = store_processed_metrics(
            connection,
            organization_id="northstar",
            team_id="northstar-platform",
            source_id="source-north-repo-ava",
            raw_data_id="raw-demo-github-ava",
            metrics=[ProcessedMetric("retry_test_metric", 10, "count")],
            observed_at=observed_at,
        )
        retry_inserted = store_processed_metrics(
            connection,
            organization_id="northstar",
            team_id="northstar-platform",
            source_id="source-north-repo-ava",
            raw_data_id="raw-demo-github-ava",
            metrics=[ProcessedMetric("retry_test_metric", 99, "count")],
            observed_at=observed_at,
        )
        saved = connection.execute(
            text(
                """
                SELECT metric_value, raw_data_id
                FROM processed_metrics
                WHERE source_id = 'source-north-repo-ava'
                  AND metric_name = 'retry_test_metric'
                  AND observed_at = :observed_at
                """
            ),
            {"observed_at": observed_at},
        ).one()

    assert first_inserted == 1
    assert retry_inserted == 0
    assert tuple(saved) == (10, "raw-demo-github-ava")


def test_processed_metric_batch_rolls_back_on_invalid_write(
    postgres_database,
) -> None:
    observed_at = datetime(2026, 12, 19, 13, 0, tzinfo=timezone.utc)
    with pytest.raises(IntegrityError):
        with postgres_database.begin() as connection:
            store_processed_metrics(
                connection,
                organization_id="northstar",
                team_id="northstar-platform",
                source_id="source-north-repo-ava",
                raw_data_id="raw-demo-github-ava",
                metrics=[
                    ProcessedMetric("transaction_first_metric", 1, "count"),
                    ProcessedMetric("", 2, "count"),
                ],
                observed_at=observed_at,
            )

    with postgres_database.connect() as connection:
        count = connection.execute(
            text(
                "SELECT count(*) FROM processed_metrics "
                "WHERE metric_name = 'transaction_first_metric'"
            )
        ).scalar_one()
    assert count == 0


@pytest.fixture
def rollback_connection(postgres_database) -> Iterator[Connection]:
    connection = postgres_database.connect()
    transaction = connection.begin()
    try:
        yield connection
    finally:
        if transaction.is_active:
            transaction.rollback()
        connection.close()


def _google_claims(
    user_id: str,
    email: str,
    *,
    subject: str | None = None,
    **overrides,
) -> dict:
    now_epoch = int(datetime.now(timezone.utc).timestamp())
    claims = {
        "iss": GOOGLE_ISSUER,
        "sub": subject or f"synthetic-google-sub-{user_id}",
        "email": email,
        "email_verified": True,
        "name": f"Test {user_id}",
        "iat": now_epoch - 30,
        "exp": now_epoch + 3600,
        # These client-side fields are deliberately ignored by authorization.
        "role": "admin",
        "organization_id": "cedar",
        "team_id": "cedar-platform",
        "user_id": "admin-demo",
    }
    claims.update(overrides)
    return claims


def _add_noah_metric(connection: Connection) -> None:
    connection.execute(
        text(
            """
            INSERT INTO raw_data (
                id, organization_id, team_id, source_id, provider_id,
                collection_run_id, source_record_key, payload,
                collected_at, payload_expires_at
            )
            VALUES (
                'stage5-raw-noah', 'northstar', 'northstar-platform',
                'source-north-repo-noah', 'github-rest', 'run-demo-github-ava',
                'stage5-security-snapshot',
                '{"synthetic": true}'::jsonb,
                '2026-12-19 12:00:00+00', '2027-01-18 12:00:00+00'
            )
            """
        )
    )
    connection.execute(
        text(
            """
            INSERT INTO processed_metrics (
                id, organization_id, team_id, source_id, raw_data_id,
                metric_name, metric_value, metric_unit, observed_at
            )
            VALUES (
                'stage5-metric-noah', 'northstar', 'northstar-platform',
                'source-north-repo-noah', 'stage5-raw-noah',
                'repository_stars', 6, 'count', '2026-12-19 12:00:00+00'
            )
            """
        )
    )


def test_streamlit_adapter_only_returns_verified_identity_claims() -> None:
    class MockStreamlitUser:
        is_logged_in = True

        def to_dict(self):
            return _google_claims(
                "member-ava",
                "ava.patel@example.test",
                role="admin",
                session_state_role="admin",
            )

    claims = verified_claims_from_streamlit_user(MockStreamlitUser())
    assert claims["sub"] == "synthetic-google-sub-member-ava"
    assert "role" not in claims
    assert "session_state_role" not in claims

    class LoggedOutUser:
        is_logged_in = False

    with pytest.raises(IdentityError, match="sign-in"):
        verified_claims_from_streamlit_user(LoggedOutUser())


@pytest.mark.parametrize(
    "overrides",
    [
        {"iss": "https://attacker.example"},
        {"sub": ""},
        {"email": "not-an-email"},
        {"email_verified": False},
        {"iat": True},
        {"exp": "later"},
    ],
)
def test_invalid_or_untrusted_google_claims_are_rejected(overrides) -> None:
    claims = _google_claims("member-ava", "ava.patel@example.test")
    claims.update(overrides)
    with pytest.raises(IdentityError):
        validate_google_identity(claims)


def test_expired_google_identity_is_rejected() -> None:
    fixed_now = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)
    claims = {
        "iss": GOOGLE_ISSUER,
        "sub": "subject-1",
        "email": "person@example.test",
        "email_verified": True,
        "iat": int(fixed_now.timestamp()) - 120,
        "exp": int(fixed_now.timestamp()) - 1,
    }
    with pytest.raises(IdentityError, match="expired"):
        validate_google_identity(claims, now=fixed_now)


def test_missing_google_identity_claim_is_rejected() -> None:
    claims = _google_claims("member-ava", "ava.patel@example.test")
    del claims["sub"]
    with pytest.raises(IdentityError, match="subject"):
        validate_google_identity(claims)


def test_known_identity_resolves_authoritative_active_account(
    rollback_connection: Connection,
) -> None:
    claims = _google_claims("member-ava", "ava.patel@example.test")
    account = provision_or_load_account(rollback_connection, claims)
    assert account.id == "member-ava"
    assert account.role == "member"
    assert account.organization_id == "northstar"
    assert account.team_id == "northstar-platform"
    assert account.status == "active"


def test_unknown_identity_is_provisioned_pending_without_scope(
    rollback_connection: Connection,
) -> None:
    claims = _google_claims(
        "new-person",
        "new.person@example.test",
        subject="google-subject-new-person",
    )
    account = provision_or_load_account(rollback_connection, claims)
    assert (account.status, account.role, account.organization_id, account.team_id) == (
        "pending",
        None,
        None,
        None,
    )
    assert load_existing_account(rollback_connection, claims) == account


def test_verified_email_cannot_link_a_different_google_subject(
    rollback_connection: Connection,
) -> None:
    claims = _google_claims(
        "new-person",
        "ava.patel@example.test",
        subject="different-subject",
    )
    with pytest.raises(IdentityConflict):
        provision_or_load_account(rollback_connection, claims)


def test_pending_and_inactive_accounts_are_denied_protected_data(
    rollback_connection: Connection,
) -> None:
    pending_claims = _google_claims("pending-demo", "pending@example.test")
    with pytest.raises(AccessDenied):
        list_processed_metrics(rollback_connection, pending_claims)

    rollback_connection.execute(
        text("UPDATE users SET status = 'inactive' WHERE id = 'member-ava'")
    )
    with pytest.raises(AccessDenied):
        list_processed_metrics(
            rollback_connection,
            _google_claims("member-ava", "ava.patel@example.test"),
        )


def test_admin_has_global_reads_and_can_assign_a_pending_user(
    rollback_connection: Connection,
) -> None:
    claims = _google_claims("admin-demo", "admin@example.test")
    global_metrics = list_processed_metrics(rollback_connection, claims)
    assert {
        row["source_id"] for row in global_metrics
    } == {"source-north-repo-ava", "source-cedar-news-ai"}
    assert len(list_raw_records(rollback_connection, claims)) == 2
    assert len(list_collection_runs(rollback_connection, claims)) == 3
    assert len(list_users(rollback_connection, claims)) == 9
    assert len(list_organizations(rollback_connection, claims)) == 2
    assert len(list_teams(rollback_connection, claims)) == 3

    assign_user_role(
        rollback_connection,
        claims,
        user_id="pending-demo",
        role="member",
        organization_id="northstar",
        team_id="northstar-data",
    )
    provisioned = load_existing_account(
        rollback_connection,
        _google_claims("pending-demo", "pending@example.test"),
    )
    assert (provisioned.role, provisioned.status, provisioned.team_id) == (
        "member",
        "active",
        "northstar-data",
    )


def test_admin_only_can_create_organizations_and_teams(
    rollback_connection: Connection,
) -> None:
    admin_claims = _google_claims("admin-demo", "admin@example.test")
    create_organization(
        rollback_connection,
        admin_claims,
        organization_id="stage5-org",
        name="Stage Five Org",
    )
    create_team(
        rollback_connection,
        admin_claims,
        team_id="stage5-team",
        organization_id="stage5-org",
        name="Stage Five Team",
        slug="stage-five",
    )
    assert any(
        team["id"] == "stage5-team"
        for team in list_teams(rollback_connection, admin_claims)
    )
    with pytest.raises(AccessDenied):
        create_organization(
            rollback_connection,
            _google_claims("manager-north-platform", "riley.chen@example.test"),
            organization_id="manager-org",
            name="Not Allowed",
        )


def test_manager_reads_and_manages_only_its_team(
    rollback_connection: Connection,
) -> None:
    claims = _google_claims(
        "manager-north-platform", "riley.chen@example.test"
    )
    metrics = list_processed_metrics(rollback_connection, claims)
    assert {row["source_id"] for row in metrics} == {"source-north-repo-ava"}
    assert len(list_tracked_sources(rollback_connection, claims)) == 3
    assert {row["id"] for row in list_users(rollback_connection, claims)} == {
        "member-ava",
        "member-noah",
    }
    assert {row["id"] for row in list_collection_runs(rollback_connection, claims)} == {
        "run-demo-github-ava"
    }
    aggregate_rows = list_team_aggregates(rollback_connection, claims)
    assert any(
        row["metric_name"] == "repository_stars" and row["metric_total"] == 42
        for row in aggregate_rows
    )
    assert list_team_aggregates(
        rollback_connection, claims, team_id="northstar-data"
    ) == []

    set_member_status(
        rollback_connection,
        claims,
        user_id="member-noah",
        status="inactive",
    )
    assert next(
        user for user in list_users(rollback_connection, claims)
        if user["id"] == "member-noah"
    )["status"] == "inactive"
    with pytest.raises(AccessDenied):
        list_processed_metrics(
            rollback_connection,
            _google_claims("member-noah", "noah.kim@example.test"),
        )
    set_member_status(
        rollback_connection,
        claims,
        user_id="member-noah",
        status="active",
    )
    assert list_processed_metrics(
        rollback_connection, claims, team_id="northstar-data"
    ) == []
    assert list_processed_metrics(
        rollback_connection, claims, organization_id="cedar"
    ) == []

    source_id = create_tracked_source(
        rollback_connection,
        claims,
        provider_id="github-rest",
        source_type="repository",
        external_id="northstar-labs/stage5",
        display_name="Stage 5 repo",
        assigned_user_id="member-noah",
    )
    set_tracked_source_active(
        rollback_connection,
        claims,
        source_id=source_id,
        is_active=False,
    )
    with pytest.raises(AccessDenied):
        create_tracked_source(
            rollback_connection,
            claims,
            provider_id="github-rest",
            source_type="repository",
            external_id="cedar-labs/not-ours",
            display_name="Out-of-scope repo",
            organization_id="cedar",
            team_id="cedar-platform",
        )
    with pytest.raises(AccessDenied):
        set_tracked_source_active(
            rollback_connection,
            claims,
            source_id="source-cedar-news-ai",
            is_active=False,
        )


def test_member_sees_own_detail_and_team_aggregates_only(
    rollback_connection: Connection,
) -> None:
    _add_noah_metric(rollback_connection)
    rollback_connection.execute(
        text(
            """
            INSERT INTO processed_metrics (
                id, organization_id, team_id, source_id, raw_data_id,
                metric_name, metric_value, metric_unit, observed_at
            )
            VALUES (
                'stage5-metric-ava-latest', 'northstar', 'northstar-platform',
                'source-north-repo-ava', 'raw-demo-github-ava',
                'repository_stars', 45, 'count', '2026-12-19 12:00:00+00'
            )
            """
        )
    )
    claims = _google_claims("member-ava", "ava.patel@example.test")
    metrics = list_processed_metrics(rollback_connection, claims)
    assert {row["source_id"] for row in metrics} == {"source-north-repo-ava"}
    assert len(list_tracked_sources(rollback_connection, claims)) == 1

    aggregates = list_team_aggregates(rollback_connection, claims)
    stars = next(row for row in aggregates if row["metric_name"] == "repository_stars")
    assert stars["metric_total"] == 51
    assert stars["observations"] == 2
    assert "source_id" not in stars
    assert "user_id" not in stars

    assert list_team_aggregates(
        rollback_connection, claims, team_id="northstar-data"
    ) == []
    assert list_processed_metrics(
        rollback_connection, claims, assigned_user_id="member-noah"
    ) == []
    with pytest.raises(AccessDenied):
        list_raw_records(rollback_connection, claims)
    with pytest.raises(AccessDenied):
        list_users(rollback_connection, claims)
    with pytest.raises(AccessDenied):
        list_collection_runs(rollback_connection, claims)


def test_member_cannot_write_or_manager_cannot_escalate_or_move_users(
    rollback_connection: Connection,
) -> None:
    member_claims = _google_claims("member-ava", "ava.patel@example.test")
    manager_claims = _google_claims(
        "manager-north-platform", "riley.chen@example.test"
    )
    with pytest.raises(AccessDenied):
        create_tracked_source(
            rollback_connection,
            member_claims,
            provider_id="github-rest",
            source_type="repository",
            external_id="northstar-labs/no-write",
            display_name="No write",
        )
    with pytest.raises(AccessDenied):
        assign_user_role(
            rollback_connection,
            manager_claims,
            user_id="member-noah",
            role="admin",
        )
    with pytest.raises(AccessDenied):
        assign_user_role(
            rollback_connection,
            manager_claims,
            user_id="member-noah",
            role="member",
            organization_id="cedar",
            team_id="cedar-platform",
        )
    with pytest.raises(AccessDenied):
        set_member_status(
            rollback_connection,
            manager_claims,
            user_id="member-lee",
            status="inactive",
        )


def test_database_role_changes_apply_immediately_without_session_role_trust(
    rollback_connection: Connection,
) -> None:
    _add_noah_metric(rollback_connection)
    claims = _google_claims("member-ava", "ava.patel@example.test")
    assert {
        row["source_id"] for row in list_processed_metrics(rollback_connection, claims)
    } == {"source-north-repo-ava"}

    rollback_connection.execute(
        text("UPDATE users SET role = 'manager' WHERE id = 'member-ava'")
    )
    assert {
        row["source_id"] for row in list_processed_metrics(rollback_connection, claims)
    } == {"source-north-repo-ava", "source-north-repo-noah"}


def test_sql_injection_like_scope_filters_are_bound_values(
    rollback_connection: Connection,
) -> None:
    claims = _google_claims("member-ava", "ava.patel@example.test")
    injected = "' OR TRUE --"
    assert list_processed_metrics(
        rollback_connection,
        claims,
        organization_id=injected,
        team_id=injected,
        source_id=injected,
        assigned_user_id=injected,
    ) == []
    assert list_team_aggregates(
        rollback_connection,
        claims,
        organization_id=injected,
        team_id=injected,
    ) == []


def test_admin_bootstrap_is_confirmed_and_one_time(
    rollback_connection: Connection,
) -> None:
    rollback_connection.execute(
        text("UPDATE users SET status = 'inactive' WHERE id = 'admin-demo'")
    )
    with pytest.raises(ValueError, match="confirmation"):
        bootstrap_first_admin(
            rollback_connection,
            user_id="pending-demo",
            confirm=False,
        )
    bootstrap_first_admin(
        rollback_connection,
        user_id="pending-demo",
        confirm=True,
    )
    promoted = rollback_connection.execute(
        text("SELECT role, status FROM users WHERE id = 'pending-demo'")
    ).one()
    assert tuple(promoted) == ("admin", "active")
    with pytest.raises(ValueError, match="already exists"):
        bootstrap_first_admin(
            rollback_connection,
            user_id="pending-demo",
            confirm=True,
        )


def test_raw_payload_expiry_keeps_admin_traceability_and_metrics(
    rollback_connection: Connection,
) -> None:
    from app.storage import expire_raw_payloads

    metric_count_before = rollback_connection.execute(
        text("SELECT count(*) FROM processed_metrics")
    ).scalar_one()
    expire_raw_payloads(
        rollback_connection,
        expired_at=datetime(2027, 1, 18, tzinfo=timezone.utc),
    )
    records = list_raw_records(
        rollback_connection,
        _google_claims("admin-demo", "admin@example.test"),
    )
    assert records
    assert all(record["payload"] is None for record in records)
    metric_count = rollback_connection.execute(
        text("SELECT count(*) FROM processed_metrics")
    ).scalar_one()
    assert metric_count == metric_count_before


def test_pipeline_preserves_raw_on_processing_failure_and_continues(
    postgres_database,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    schedule_time = datetime(2026, 12, 20, 13, 15, tzinfo=timezone.utc)
    failing_external_id = "northstar-labs/platform-api"
    github_response = {
        "stargazers_count": 12,
        "forks_count": 3,
        "open_issues_count": 2,
        "pushed_at": "2026-12-20T12:00:00Z",
    }

    def fake_github_fetch(external_id: str) -> dict:
        if external_id == failing_external_id:
            return {
                "stargazers_count": 12,
                "forks_count": 3,
                "pushed_at": "2026-12-20T12:00:00Z",
            }
        return github_response

    def fake_pypi_fetch(package: str, period: str | None = None) -> dict:
        return {
            "package": package,
            "type": "recent_downloads",
            "data": {"last_day": 10, "last_week": 70, "last_month": 300},
        }

    monkeypatch.setattr(collect.github, "fetch_repository", fake_github_fetch)
    monkeypatch.setattr(collect.pypi, "fetch_recent_downloads", fake_pypi_fetch)
    monkeypatch.setattr(
        collect.hacker_news,
        "search_stories",
        lambda query: {"hits": [], "nbHits": 0},
    )

    first_run = collect.run_collection(postgres_database, scheduled_at=schedule_time)

    assert first_run["failed"] == 1
    assert first_run["succeeded"] == 6
    assert first_run["records_collected"] == 7
    assert first_run["metrics_written"] == 18
    failed_source = next(
        source
        for source in first_run["sources"]
        if source["source_id"] == "source-north-repo-ava"
    )
    assert failed_source["error_category"] == "validation"

    with postgres_database.connect() as connection:
        failed_raw = connection.execute(
            text(
                """
                SELECT raw.id, raw.payload
                FROM raw_data AS raw
                WHERE raw.collection_run_id = :run_id
                  AND raw.source_id = 'source-north-repo-ava'
                """
            ),
            {"run_id": failed_source["run_id"]},
        ).one()
        failed_metric_count = connection.execute(
            text(
                "SELECT count(*) FROM processed_metrics WHERE raw_data_id = :raw_id"
            ),
            {"raw_id": failed_raw.id},
        ).scalar_one()
    assert failed_raw.payload["forks_count"] == 3
    assert failed_metric_count == 0

    monkeypatch.setattr(
        collect.github, "fetch_repository", lambda external_id: github_response
    )
    retry_run = collect.run_collection(postgres_database, scheduled_at=schedule_time)
    assert retry_run["failed"] == 0
    assert retry_run["metrics_written"] == 3

    with postgres_database.connect() as connection:
        slot_metric_count = connection.execute(
            text(
                """
                SELECT count(*)
                FROM processed_metrics AS metric
                JOIN raw_data AS raw
                  ON raw.id = metric.raw_data_id
                 AND raw.organization_id = metric.organization_id
                 AND raw.team_id = metric.team_id
                 AND raw.source_id = metric.source_id
                WHERE metric.observed_at = :observed_at
                """
            ),
            {"observed_at": datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)},
        ).scalar_one()
    assert slot_metric_count == 21


def test_pipeline_continues_after_permanent_provider_http_failure(
    postgres_database,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    schedule_time = datetime(2026, 12, 20, 19, 0, tzinfo=timezone.utc)
    failing_external_id = "northstar-labs/platform-api"

    def fake_github_fetch(external_id: str) -> dict:
        if external_id == failing_external_id:
            raise ProviderHTTPError(404)
        return {
            "stargazers_count": 12,
            "forks_count": 3,
            "open_issues_count": 2,
            "pushed_at": "2026-12-20T12:00:00Z",
        }

    monkeypatch.setattr(collect.github, "fetch_repository", fake_github_fetch)
    monkeypatch.setattr(
        collect.pypi,
        "fetch_recent_downloads",
        lambda package: {
            "package": package,
            "data": {"last_day": 10, "last_week": 70, "last_month": 300},
        },
    )
    monkeypatch.setattr(
        collect.hacker_news,
        "search_stories",
        lambda query: {"hits": [], "nbHits": 0},
    )

    summary = collect.run_collection(postgres_database, scheduled_at=schedule_time)

    assert summary["failed"] == 1
    assert summary["succeeded"] == 6
    failed_source = next(
        source
        for source in summary["sources"]
        if source["source_id"] == "source-north-repo-ava"
    )
    assert failed_source["error_category"] == "http_404"
    assert failed_source["records_collected"] == 0
    assert summary["metrics_written"] == 18
