"""Non-root entry point. No secrets on the command line or in CloudWatch."""
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys
import time
import tomllib

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

ROOT = PurePosixPath("/opt/team-data-hub")
REGION = "ap-south-2"
GROUP = "/team-data-hub/app"


def aws(*args):
    return subprocess.run(
        ["aws", *args, "--region", REGION, "--no-cli-pager", "--output", "json"],
        check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30,
    ).stdout


class ValidationError(ValueError):
    """Only fixed, non-sensitive codes may reach the operator."""


def require(valid, code):
    if not valid:
        raise ValidationError(code)


def parameter(name):
    item = json.loads(aws("ssm", "get-parameter", "--with-decryption",
                          "--name", "/team-data-hub/" + name))["Parameter"]
    require(item["Type"] == "SecureString", "PARAMETER_TYPE")
    require(item["Value"].strip(), "PARAMETER_EMPTY")
    return item["Value"].strip()


def validate_url(value):
    try:
        url = make_url(value)
    except (ArgumentError, ValueError):
        raise ValidationError("URL_PARSE_OR_PORT") from None
    require(url.drivername == "postgresql+psycopg", "URL_DRIVER")
    require(url.username == "tdh_app", "URL_LOGIN")
    require(url.password, "URL_PASSWORD_MISSING")
    require(url.database == "team_data_hub", "URL_DATABASE")
    require(url.port == 5432, "URL_PORT")
    require(url.host and url.host.endswith(".ap-south-2.rds.amazonaws.com"), "URL_HOST")
    require(url.query.get("sslmode") == "verify-full", "URL_SSLMODE")
    require(url.query.get("sslrootcert") == str(ROOT / "rds.pem"), "URL_CA_PATH")
    require(len(url.query) == 2, "URL_EXTRA_OPTIONS")
    return url


def event(job, status, **counts):
    # Send only fixed event names and numeric counts. No child output or exception text.
    msg = json.dumps({"job": job, "status": status, **counts})
    print(msg, flush=True)
    stream = "host-" + job
    try:
        aws("logs", "create-log-stream", "--log-group-name", GROUP, "--log-stream-name", stream)
    except subprocess.CalledProcessError as exc:
        if b"ResourceAlreadyExistsException" not in exc.stderr:
            raise
    aws("logs", "put-log-events", "--log-group-name", GROUP, "--log-stream-name", stream,
        "--log-events", json.dumps([{"timestamp": time.time_ns() // 1000000, "message": msg}]))


def oauth_config(site):
    config = parameter("streamlit-auth")
    auth = tomllib.loads(config)["auth"]
    if (auth["redirect_uri"] != "https://" + site + "/oauth2callback"
            or auth["server_metadata_url"] != "https://accounts.google.com/.well-known/openid-configuration"
            or not auth["client_id"].endswith(".apps.googleusercontent.com")
            or not auth["client_secret"] or len(auth["cookie_secret"]) < 32):
        raise ValueError("Check OAuth configuration")
    return config


def confirm_admin(db, email):
    from app.auth.bootstrap import bootstrap_first_admin

    account = db.execute(text(
        "SELECT id, role, status FROM users WHERE email = :email"
    ), {"email": email.strip().lower()}).one_or_none()
    if account is None:
        sys.exit("No matching Google account. Verify sign-in and email.")
    if account.role == "admin" and account.status == "active":
        return
    if account.status != "pending":
        sys.exit("Account is not pending.")
    bootstrap_first_admin(db, user_id=account.id, confirm=True)


def preflight(diagnostic):
    stage = "PARAMETER_READ"
    try:
        value = parameter("database-url")
        stage = "URL_PARSE"
        url = validate_url(value)
        stage = "ENGINE_SETUP"
        engine = create_engine(url, connect_args={"connect_timeout": 8})
        stage = "DB_CONNECT"
        with engine.connect() as db:
            stage = "DB_QUERY"
            row = db.execute(text("""
                SELECT current_user, ssl, (SELECT count(*) FROM providers),
                       has_schema_privilege(current_user, 'public', 'CREATE')
                FROM pg_stat_ssl WHERE pid=pg_backend_pid()
            """)).one()
            require(row[0] == "tdh_app", "DB_LOGIN")
            require(row[1] is True, "DB_TLS")
            require(row[2] == 3, "DB_PROVIDER_COUNT")
            require(row[3] is False, "DB_SCHEMA_CREATE")
        if diagnostic:
            print("DB_CHECK_PASSED")
        else:
            stage = "CLOUDWATCH"
            event("check", "passed")
        return 0
    except ValidationError as exc:
        sys.exit(f"check failed [{exc}]")
    except Exception:
        sys.exit(f"check failed [{stage}]")


def run(job):
    if job in {"check", "diagnose"}:
        return preflight(job == "diagnose")
    if job == "oauth":
        oauth_config(sys.argv[2])
        return 0
    url = validate_url(parameter("database-url"))
    if job in {"admin-email", "sources", "metrics"}:
        engine = create_engine(url, connect_args={"connect_timeout": 8})
        with engine.begin() as db:
            if job == "admin-email":
                confirm_admin(db, sys.stdin.readline())
            else:
                condition = "" if job == "sources" else """
                    AND EXISTS (SELECT FROM processed_metrics m WHERE m.source_id=s.id
                                AND m.observed_at >= now() - interval '6 hours')"""
                if not db.execute(text("SELECT EXISTS (SELECT FROM tracked_sources s "
                                       "WHERE s.is_active " + condition + ")")).scalar_one():
                    sys.exit("No active source or recent metrics. Timers left unchanged.")
        return 0
    if job == "web":
        config = oauth_config(os.environ["SITE"])
        directory = Path(os.environ["HOME"]) / ".streamlit"
        directory.mkdir(mode=0o700, exist_ok=True)
        with (directory / "secrets.toml").open("w", encoding="utf-8") as file:
            file.write(config)
        event(job, "starting")
        os.environ["DATABASE_URL"] = url.render_as_string(hide_password=False)
        return os.execv(sys.executable, [sys.executable, "-m", "streamlit", "run", "streamlit_app.py",
                 "--server.address=127.0.0.1", "--server.port=8501", "--server.headless=true",
                 "--browser.serverAddress=" + os.environ["SITE"], "--browser.serverPort=443",
                 "--browser.gatherUsageStats=false", "--client.showErrorDetails=none"])
    env = dict(os.environ, DATABASE_URL=url.render_as_string(hide_password=False))
    if job == "bootstrap":
        return subprocess.run([sys.executable, "-m", "app.auth.bootstrap", *sys.argv[2:]],
                              env=env, timeout=60).returncode
    if job == "collect" and os.getenv("USE_GITHUB_TOKEN") == "yes":
        env["GITHUB_TOKEN"] = parameter("github-token")
    result = subprocess.run([sys.executable, "-m", "app." + job], env=env, capture_output=True,
                            timeout=1500)
    summary = json.loads(result.stdout)
    counts = {k: int(summary[k]) for k in ("source_count", "failed", "metrics_written",
                                          "expired_payloads") if k in summary}
    event(job, "failed" if result.returncode else "succeeded", **counts)
    return result.returncode


if __name__ == "__main__":
    os.umask(0o077)
    job = sys.argv[1]
    if job not in {"web", "check", "diagnose", "bootstrap", "collect", "retention",
                   "oauth", "admin-email", "sources", "metrics"}:
        sys.exit("Unknown task")
    try:
        sys.exit(run(job))
    except Exception as exc:
        sys.exit(f"{job} failed ({type(exc).__name__}). Check parameters, TLS and AWS permissions.")
