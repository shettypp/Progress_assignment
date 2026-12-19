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
from app.collectors.http import ProviderHTTPError
from app.db import create_database_engine
from app.processing.common import ProcessedMetric
from app.storage import store_processed_metrics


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
