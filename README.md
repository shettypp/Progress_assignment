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
- **Stage 4:** Provider metric processing, idempotent persistence, collection
  orchestration, bounded transient retries, and retention command added.
- **Not implemented yet:** A scheduler, Google OIDC, authorization enforcement,
  Streamlit interface, CI/CD, and AWS deployment.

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

Set `DATABASE_URL` in the current PowerShell session; the command-line modules
read environment variables directly and do not load `.env` files. Replace the
placeholders with local database credentials. No database credentials are
stored in source code. Public GitHub repository requests work without a token;
optionally set `GITHUB_TOKEN` to raise the documented rate limit. Never commit
that token.

Collectors call GitHub `GET /repos/{owner}/{repo}`, PyPI Stats
`/api/packages/{package}/recent` and HN Algolia `/api/v1/search` for stories.
GitHub and PyPI rate behavior is documented and handled conservatively; HN
Algolia has no verified published numeric quota. Requests time out after 15
seconds. The pipeline retries connection failures and selected transient HTTP
responses at most three times. It honors `Retry-After` up to a 60-second
in-process wait budget; a longer provider delay is deferred instead of being
retried early. Permanent client errors are not retried.

The collection module loads enabled tracked sources and records a separate
run per source. It stores each complete provider response as raw JSON before
processing. Metrics for a source are committed together; if processing or a
metric write fails, raw data remains available and no partial metric batch is
committed. A failed source does not prevent other sources from being processed.
Each invocation is assigned a UTC six-hour observation slot. Re-running inside
that slot creates a new run attempt but uses the same metric observation key,
so existing metrics are not duplicated or overwritten. A later six-hour slot
is a new observation, even if a provider returns the same values.

PyPI's unfiltered `recent` response contains daily, weekly, and monthly
download windows in one API response. Its data is updated once daily, so
six-hour polls can repeat the same values. GitHub's `open_issues_count` can
include pull requests. Hacker News metrics are explicitly totals over the
stories retrieved by the bounded search request, not all matching stories;
Algolia's `nbHits` may be approximate. None of these metrics proves that an
employee adopted or used an AI tool.

The deployed scheduler is deferred. At deployment, invoke collection every six
hours and retention cleanup once daily. The modules can be run manually with
these PowerShell commands after setting `DATABASE_URL`:

```powershell
$env:DATABASE_URL = "postgresql+psycopg://<user>:<password>@localhost:5432/team_data_hub"
.\.venv\Scripts\python.exe -m app.collect
.\.venv\Scripts\python.exe -m app.retention
```

The collection command prints a JSON summary and exits nonzero if any source
fails. Logs are JSON events with provider, source ID, run ID, duration,
outcome, and safe error category; tokens, connection strings, and raw payloads
are not logged. Retention expires payload JSON older than 30 days while
preserving traceability metadata and processed metric foreign keys.

Run the schema and fictional seed fixtures against a newly created local
database:

```powershell
psql --host localhost --username your_user --dbname team_data_hub `
  -v ON_ERROR_STOP=1 -f sql/001_schema.sql
psql --host localhost --username your_user --dbname team_data_hub `
  -v ON_ERROR_STOP=1 -f sql/002_seed.sql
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
.\.venv\Scripts\python.exe -m compileall -q app tests
.\.venv\Scripts\python.exe -m pip check
```

The placeholder credentials above are examples only. Use local credentials
only; never commit `.env` or Streamlit secrets. If `TEST_DATABASE_URL` is
unset, PostgreSQL-specific tests are skipped; SQLite is not used as a
PostgreSQL integration substitute.

## Project layout

- `app/`: Application package and database engine setup.
- `app/collectors/`: Provider request clients.
- `app/processing/`: Independently testable provider transformations.
- `app/collect.py`: Six-hour collection orchestration and executable entry point.
- `app/retention.py`: Executable daily raw-payload cleanup.
- `sql/`: Plain PostgreSQL schema, synthetic seed data, and example queries.
- `tests/`: Mocked provider/processing tests and PostgreSQL integration tests.
- `docs/architecture.md`: Architecture, relational model, and design notes.
- `docs/decision-log.md`: Decisions and trade-offs.
- `docs/ai-working-log.md`: Verified setup issues, fixes, and work history.

See [docs/architecture.md](docs/architecture.md) for the architecture and
database design.
