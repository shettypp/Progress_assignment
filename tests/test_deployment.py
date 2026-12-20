"""Offline deployment checks. No AWS calls, service starts or database writes."""
from configparser import ConfigParser
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from deploy import runtime

HERE = Path(__file__).resolve().parents[1] / "deploy"
URL = ("postgresql+psycopg://tdh_app:example@team-data-hub.test.ap-south-2.rds.amazonaws.com"
       ":5432/team_data_hub?sslmode=verify-full&sslrootcert=/opt/team-data-hub/rds.pem")


def test_verified_app_connection_only():
    assert runtime.validate_url(URL).username == "tdh_app"
    for old, new in [("tdh_app", "tdh_owner"), ("verify-full", "require"),
                     ("rds.pem", "other.pem"), ("amazonaws.com", "example.org"),
                     ("5432", "5000"), ("team_data_hub", "other")]:
        with pytest.raises(ValueError):
            runtime.validate_url(URL.replace(old, new))
    with pytest.raises(ValueError):
        runtime.validate_url(URL + "&host=localhost")


def test_secure_parameter_required(monkeypatch):
    monkeypatch.setattr(runtime, "aws", lambda *a: '{"Parameter":{"Type":"String"}}')
    with pytest.raises(ValueError):
        runtime.parameter("database-url")


def test_web_configuration(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("SITE", "sample.duckdns.org")
    config = (HERE.parent / ".streamlit" / "secrets.example.toml").read_text()
    config = config.replace("<generate-a-random-secret>", "x"*48)
    monkeypatch.setattr(runtime, "parameter", lambda key: URL if key == "database-url" else config)
    with pytest.raises(ValueError):
        runtime.run("web")
    config = config.replace("http://localhost:8501", "https://sample.duckdns.org")
    monkeypatch.setattr(runtime, "event", lambda *a: None)
    monkeypatch.setattr(runtime.os, "execv", lambda _, args: args_seen.extend(args))
    monkeypatch.setenv("DATABASE_URL", "")
    args_seen = []
    runtime.run("web")
    assert "--server.address=127.0.0.1" in args_seen and URL not in args_seen
    assert (tmp_path / ".streamlit/secrets.toml").read_text() == config


@pytest.mark.parametrize("job", ["collect", "retention"])
def test_jobs_forward_only_safe_counts(monkeypatch, job):
    calls = []
    monkeypatch.setattr(runtime, "parameter", lambda _: URL)
    monkeypatch.setattr(runtime, "aws", lambda *args: calls.append(args))
    monkeypatch.setattr(runtime.subprocess, "run", lambda *args, **kwargs:
                        SimpleNamespace(stdout=b'{"failed":1,"sources":["private"]}', returncode=1))
    assert runtime.run(job) == 1
    message = json.loads(json.loads(calls[-1][-1])[0]["message"])
    assert message == {"job": job, "status": "failed", "failed": 1}


def test_units_and_sql():
    for file in HERE.glob("tdh-*"):
        config = ConfigParser(interpolation=None)
        config.read(file)
        if file.suffix == ".timer":
            assert config["Timer"]["Unit"].replace(file.stem[4:], "") == "tdh-job@.service"
            assert config["Timer"]["OnCalendar"].endswith(" UTC")
        else:
            service = config["Service"]
            assert service.get("User") == "team-data-hub" or service.getboolean("DynamicUser")
    sql = (HERE / "initialize.sql").read_text()
    assert r"\ir ../sql/initialize_production.sql" in sql and "002_seed" not in sql
    assert r"\password tdh_app" in sql and "GRANT ALL" not in sql.upper()


@pytest.mark.parametrize("state", ["missing", "member", "admin", "pending"])
def test_admin_confirmation(monkeypatch, state):
    from app.auth import bootstrap

    promoted = []
    monkeypatch.setattr(bootstrap, "bootstrap_first_admin",
                        lambda db, **kwargs: promoted.append(kwargs))
    account = None if state == "missing" else SimpleNamespace(
        id="candidate", role=None if state == "pending" else state,
        status="pending" if state == "pending" else "active")

    def execute(sql, params):
        assert "WHERE email = :email" in str(sql)
        assert params == {"email": "operator@example.test"}
        return SimpleNamespace(one_or_none=lambda: account)

    db = SimpleNamespace(execute=execute)
    if state in {"missing", "member"}:
        with pytest.raises(SystemExit):
            runtime.confirm_admin(db, "Operator@example.test")
    else:
        runtime.confirm_admin(db, "Operator@example.test")
    assert promoted == ([{"user_id": "candidate", "confirm": True}] if state == "pending" else [])


@pytest.mark.parametrize("job", ["sources", "metrics"])
def test_stop_before_timers(monkeypatch, job):
    from contextlib import nullcontext

    def execute(sql):
        assert "is_active" in str(sql)
        assert ("observed_at" in str(sql)) == (job == "metrics")
        return SimpleNamespace(scalar_one=lambda: False)

    db = SimpleNamespace(execute=execute)
    monkeypatch.setattr(runtime, "parameter", lambda _: URL)
    monkeypatch.setattr(runtime, "create_engine",
                        lambda *a, **kw: SimpleNamespace(begin=lambda: nullcontext(db)))
    with pytest.raises(SystemExit, match="Timers left unchanged"):
        runtime.run(job)


@pytest.mark.parametrize("old,new,code", [
    ("postgresql+psycopg", "postgresql", "URL_DRIVER"),
    ("tdh_app", "other", "URL_LOGIN"),
    ("example@", "@", "URL_PASSWORD_MISSING"),
    ("team_data_hub", "other", "URL_DATABASE"),
    ("5432", "123", "URL_PORT"),
    ("5432", "private-marker", "URL_PARSE_OR_PORT"),
    ("amazonaws.com", "invalid", "URL_HOST"),
    ("verify-full", "require", "URL_SSLMODE"),
    ("rds.pem", "other", "URL_CA_PATH"),
    ("rds.pem", "rds.pem&host=other", "URL_EXTRA_OPTIONS"),
])
def test_safe_url_failure(monkeypatch, capsys, old, new, code):
    monkeypatch.setattr(runtime, "parameter", lambda _: URL.replace(old, new))
    with pytest.raises(SystemExit) as error:
        runtime.run("check")
    assert str(error.value) == f"check failed [{code}]"
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("kind,value,code", [
    ("String", "private-marker", "PARAMETER_TYPE"),
    ("SecureString", " ", "PARAMETER_EMPTY"),
])
def test_parameter_labels(monkeypatch, kind, value, code):
    monkeypatch.setattr(runtime, "aws", lambda *args: json.dumps(
        {"Parameter": {"Type": kind, "Value": value}}))
    with pytest.raises(SystemExit) as error:
        runtime.run("diagnose")
    assert str(error.value) == f"check failed [{code}]"


@pytest.mark.parametrize("row,code", [
    (("other", True, 3, False), "DB_LOGIN"),
    (("tdh_app", False, 3, False), "DB_TLS"),
    (("tdh_app", True, 2, False), "DB_PROVIDER_COUNT"),
    (("tdh_app", True, 3, True), "DB_SCHEMA_CREATE"),
    (("tdh_app", True, 3, False), None),
])
def test_read_only_diagnosis(monkeypatch, capsys, row, code):
    from contextlib import nullcontext

    monkeypatch.setattr(runtime, "parameter", lambda _: URL)
    monkeypatch.setattr(runtime, "event", lambda *a: pytest.fail("CloudWatch write"))
    db = SimpleNamespace(execute=lambda sql: SimpleNamespace(one=lambda: row))
    monkeypatch.setattr(runtime, "create_engine",
                        lambda *a, **kw: SimpleNamespace(connect=lambda: nullcontext(db)))
    if code:
        with pytest.raises(SystemExit) as error:
            runtime.run("diagnose")
        assert str(error.value) == f"check failed [{code}]"
    else:
        assert runtime.run("diagnose") == 0
        assert capsys.readouterr().out == "DB_CHECK_PASSED\n"


def test_untrusted_exception_is_hidden(monkeypatch, capsys):
    def fail(*args, **kwargs):
        raise ValueError("private-marker " + URL)

    monkeypatch.setattr(runtime, "parameter", lambda _: URL)
    monkeypatch.setattr(runtime, "create_engine", fail)
    with pytest.raises(SystemExit) as error:
        runtime.run("check")
    assert str(error.value) == "check failed [ENGINE_SETUP]"
    assert capsys.readouterr() == ("", "")
