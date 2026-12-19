# Team Data Hub

**Progress Software take-home assignment**
Author: Prajna

An AI Adoption & Engineering Activity Hub designed to combine GitHub REST API,
PyPI Stats, and Hacker News Algolia ecosystem signals. Package downloads and
news engagement are ecosystem signals; they are not evidence of actual
employee AI adoption.

## Stage status

- **Stage 1:** Workspace initialized.
- **Stage 2:** PostgreSQL schema, synthetic seed data, SQL examples, database
  configuration, tests, and architecture documentation established.
- **Stage 3:** GitHub, PyPI Stats, and Hacker News Algolia request clients,
  parameterized raw JSON storage, retry idempotency, and 30-day payload expiry
  added with tests.
- **Not implemented yet:** Daily scheduler, metric processing, Google OIDC,
  authorization enforcement, Streamlit interface, CI/CD, and AWS deployment.

## Requirements

- Python 3.12
- PostgreSQL (the schema uses PostgreSQL JSONB and constraints)
- Git

The Docker CLI may be used for a local PostgreSQL test service if its engine is
available. SQLAlchemy Core, Psycopg 3, and pytest are listed in
`requirements.txt`. Streamlit and Google OIDC dependencies will be added when
their application components are implemented.

Psycopg uses the system `libpq` client library. Install PostgreSQL client
tools/server locally and make its library available to Python before connecting.
On machines whose Windows Application Control blocks SQLAlchemy's compiled
wheel, the supported pure-Python build can be installed from PowerShell with:

```powershell
$env:DISABLE_SQLALCHEMY_CEXT = "1"
.\.venv\Scripts\python.exe -m pip install --force-reinstall --no-deps --no-binary=SQLAlchemy SQLAlchemy
Remove-Item Env:DISABLE_SQLALCHEMY_CEXT
```

## Local setup (PowerShell)

From the project directory:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Set `DATABASE_URL` locally (for example in an ignored `.env` file loaded by a
future application entry point). The database engine reads this variable; no
database credentials are stored in source code. Public GitHub repository
requests work without a token; optionally set `GITHUB_TOKEN` to raise the
documented rate limit. Never commit that token.

Collectors currently call GitHub `GET /repos/{owner}/{repo}`, PyPI Stats
`/api/packages/{package}/recent?period=day`, and HN Algolia
`/api/v1/search` for stories. GitHub and PyPI rate behavior is documented and
handled conservatively; HN Algolia has no verified published numeric quota.
The collectors surface HTTP and retry metadata but do not retry automatically.
PyPI data updates daily, and HN search results are bounded to 100 hits per
request.

Run the schema and fictional seed fixtures against a newly created local
database:

```powershell
psql "$env:DATABASE_URL" -v ON_ERROR_STOP=1 -f sql/001_schema.sql
psql "$env:DATABASE_URL" -v ON_ERROR_STOP=1 -f sql/002_seed.sql
```

Seed values are explicitly synthetic and are not API responses. The SQL files
are intended for a fresh database; `CREATE TABLE IF NOT EXISTS` and seed
`ON CONFLICT` clauses make a repeated initial setup safe for these fixtures.

## Tests

Provider collector tests use mocked HTTP responses and need no network. The
PostgreSQL integration tests require `TEST_DATABASE_URL` pointing to an
isolated database whose name contains `test` as a separate component (for
example, `team_data_hub_test`). They create and remove only a uniquely named
temporary schema inside that database. PostgreSQL-specific tests are never
substituted with SQLite.

```powershell
$env:TEST_DATABASE_URL = "postgresql+psycopg://user:password@localhost:5432/team_data_hub_test"
.\.venv\Scripts\python.exe -m pytest -q
```

Use local credentials only; never commit `.env` or Streamlit secrets.

## Project layout

- `app/`: Application package and database engine setup.
- `app/collectors/`: Provider request clients; `app/processing/` and
  `app/auth/` remain component boundaries for later stages.
- `sql/`: Plain PostgreSQL schema, synthetic seed data, and example queries.
- `tests/`: Database configuration and PostgreSQL integration tests.
- `docs/architecture.md`: Architecture, relational model, and design notes.
- `docs/decision-log.md`: Decisions and trade-offs.
- `docs/ai-working-log.md`: Verified setup issues, fixes, and work history.

See [docs/architecture.md](docs/architecture.md) for the architecture and
database design.
