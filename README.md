# Team Data Hub

[Open the live dashboard](https://team-data-hub-prajna.duckdns.org) | [Evaluation](docs/evaluation.md) | [Operations and cost](docs/operations.md) | [Demo and submission](docs/submission.md) | [One-page AI log](docs/ai-working-log.pdf) | [Text](docs/ai-working-log.md)

Progress Software take-home by Prajna. An engineering team can track a public repository, package and discussion topic together. Use history and freshness to judge whether an observed change deserves investigation. Stars, downloads and discussion measure public activity. They cannot demonstrate employee AI adoption or productivity.

**Access.** Sign in with your own Google account. During OAuth testing the operator must first add you to the test audience. A first login remains pending until an Admin approves it. No shared credentials. Live Admin and Manager flows were exercised. Live Member and assessor access and a timer-triggered run remain unverified.

### Evaluator Access

The live application supports Google sign-in for external users. As part of the application's role-based access control, newly registered accounts require Administrator approval before accessing dashboard data.

To request evaluation access:

1. Sign in to the live application using your Google account.
2. Your account will be registered and marked as pending approval.
3. Contact prajnashetty440@gmail.com to request access.

This approval mechanism is intentional and ensures secure tenant isolation and prevents unauthorized access to organizational data.

## Architecture and data model

```mermaid
flowchart LR
  User[Browser] -->|HTTPS| Proxy[Caddy on EC2]
  Proxy -->|loopback| UI[Streamlit]
  UI <--> Google[Google OIDC]
  UI --> Policy[Role and tenant checks]
  Policy --> DB[(Private RDS PostgreSQL 17)]
  Timer[systemd timers] --> Jobs[Collection and retention on EC2]
  Jobs --> APIs[GitHub / PyPI Stats / HN Algolia]
  Jobs -->|Raw JSON and metrics| DB
  Store[SSM SecureString] --> UI
  Store --> Jobs
  Jobs --> CW[CloudWatch]
  Actions[GitHub CI then CD] -->|OIDC| Command[Fixed SSM document]
  Command -->|Checked release| UI
  Command -->|Deployment receipt| CW
```

One Python codebase runs the web service and short-lived jobs. PostgreSQL keeps tenant checks, raw provenance and time series in one transaction-capable store. A single host keeps operation simple but creates a failure domain.

- **Identity** - `organizations` contain `teams`. Active scoped `users` belong to a matching organisation and team. Pending users have no scope. Admin access is global.
- **Inputs** - each team links `tracked_sources` to `providers`, optionally assigning a Member. Each attempt has a `collection_runs` row.
- **Evidence** - `raw_data` links the source and run. `processed_metrics` references the raw row and is unique by source, metric and observation time. Composite keys guard tenant consistency. [Schema](sql/001_schema.sql) | [Design and indexes](docs/architecture.md).

## Production and delivery

[CI](.github/workflows/ci.yml) tests every push and PR. [CD](.github/workflows/cd.yml) accepts successful main pushes and assumes a narrow AWS role through OIDC. The locked SSM command checks the current SHA and CI, pauses timers, verifies database and HTTPS health and restores the preceding revision on failed rollout. Dependency, SQL and unit changes require separate review. No production seed or database initialization runs during CD.

[Host setup](docs/stage-8c.md) | [First release](docs/stage-8c-release.md) | [Console activation and rollback](docs/stage-8d.md) | [Decisions](docs/decision-log.md). For an existing deployment skip first-time setup. The first verified automatic delivery was [CD #3](https://github.com/shettypp/Progress_assignment/actions/runs/50655073044).

**Sizing.** At 3,000 registrations, 300 daily users, 10 concurrent sessions and 20 active sources, budget about USD 49.41/month before tax and credits. This is a low-traffic planning case. Capacity has not been load-tested. See [assumptions and limitations](docs/operations.md).

**Index choices.** Use unique OIDC subject lookup for login, team/provider plus run time for freshness, and organisation/team/time for chart reads. Unique source/metric/time enforces retry safety. Review plans before adding JSONB indexes because the UI reads processed columns. See [example joins and aggregates](sql/example_queries.sql).

## Requirements

- Python 3.12
- PostgreSQL (the schema uses PostgreSQL JSONB and constraints)
- Git

The Docker CLI is used for the reproducible Linux/PostgreSQL test run. The
requirements install SQLAlchemy Core, pytest, Streamlit's supported
authentication extra, and Psycopg 3. Linux installs `psycopg[binary]` through
an OS marker, so CI/AWS do not need an after-failure manual install. Windows
uses Psycopg's pure-Python package and requires a compatible `libpq` client
library for direct PostgreSQL connections. Do not disable Windows Application
Control; use the documented disposable Linux test runner if the host blocks
native database libraries.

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

Production systemd timers schedule collection every six hours and retention daily. The modules can be run manually with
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

Create an empty local database named `team_data_hub` with PostgreSQL 17 and
replace `your_user` with its owner. Choose **one** setup path.

**Interactive Google login** requires a clean database without a seeded Admin.
Run the following once, then follow Google sign-in below. The two inserts
create local tenant scope so the Admin can approve a Manager. Use a second
Google identity as Manager to add sources before running collection.

```powershell
psql -h localhost -U your_user -d team_data_hub -v ON_ERROR_STOP=1 -f sql/initialize_production.sql
psql -h localhost -U your_user -d team_data_hub -v ON_ERROR_STOP=1 -c "INSERT INTO organizations(id,name) VALUES ('local','Local demo'); INSERT INTO teams(id,organization_id,name,slug) VALUES ('local-team','local','Engineering','engineering');"
```

**Synthetic SQL exploration** uses a separate fresh local database instead.
The seeded Admin has a fictional subject and blocks first-Admin bootstrap.
Never run this path in production.

```powershell
psql --host localhost --username your_user --dbname team_data_hub `
  -v ON_ERROR_STOP=1 -f sql/001_schema.sql
psql --host localhost --username your_user --dbname team_data_hub `
  -v ON_ERROR_STOP=1 -f sql/002_seed.sql
psql --host localhost --username your_user --dbname team_data_hub `
  -v ON_ERROR_STOP=1 -f sql/003_inactive_users.sql
```

Seed values are explicitly synthetic and are not API responses. The SQL files
are intended for a fresh database; `CREATE TABLE IF NOT EXISTS` and seed
`ON CONFLICT` clauses make a repeated initial setup safe for these fixtures.
Migration `003_inactive_users.sql` expands the supported account status to
include `inactive` while retaining the existing role/scope consistency checks.

## Google sign-in and account approval

The minimal sign-in page uses Streamlit's native `st.login`, `st.user`, and
`st.logout` OIDC support. The adapter accepts only the configured Google
issuer, a stable subject, a verified email, and a valid token time window.
The database stores the Google subject; because there is one configured issuer,
no separate issuer column is needed. A first sign-in creates a pending account
with no role or tenant scope. Email domains never grant roles.

1. In Google Cloud Console, create/select a project and configure the OAuth
   consent screen as **External**. While the app is in Testing, add the
   intended Admin, Manager, Member, and assessor Google accounts under **Test
   users**. Each assessor signs in with their own account; never share Google
   passwords.
2. Create an OAuth client ID of type **Web application**. Add the exact local
   authorized redirect URI `http://localhost:8501/oauth2callback`. When
   deployed, also add `https://<deployed-host>/oauth2callback`.
3. Copy `.streamlit\secrets.example.toml` to
   `.streamlit\secrets.toml`. Set the client ID/secret, the matching
   `redirect_uri`, and a fresh random `cookie_secret`. Keep the real file
   local; `.gitignore` excludes it. For deployment, provide the same values
   through the hosting platform's secret store, not source control.
4. Start the dashboard with:

   ```powershell
   $env:DATABASE_URL = "postgresql+psycopg://<user>:<password>@localhost:5432/team_data_hub"
   .\.venv\Scripts\python.exe -m streamlit run streamlit_app.py
   ```

5. To bootstrap the first Admin, first sign in once with the intended owner
   Google account so it is created as pending. Verify there is no active Admin
   and find the pending account ID using an operator-only PostgreSQL session:

   ```powershell
   psql --host localhost --username your_user --dbname team_data_hub `
     -c "SELECT id, email FROM users WHERE status = 'pending' ORDER BY created_at;"
   psql --host localhost --username your_user --dbname team_data_hub `
     -c "SELECT count(*) FROM users WHERE role = 'admin' AND status = 'active';"
   .\.venv\Scripts\python.exe -m app.auth.bootstrap --user-id <pending-user-id> --confirm
   ```

   The command requires explicit confirmation, takes a PostgreSQL transaction
   advisory lock, and refuses to run if an active Admin already exists. The
   Admin can assign subsequent pending assessor accounts to the appropriate
   role/team in the dashboard. No password is shared and no bypass login is
   provided.

Authentication establishes a Google identity; authorization reloads the
account's current role/status/scope from PostgreSQL for each service operation.
The permission policy is:

| Role | Scope and permissions |
|---|---|
| Admin | Global reads; manage organisations, teams, user roles/status, and sources; raw records and global collection status |
| Manager | Exactly one organisation/team; team details, aggregates, users, sources, and collection status; can manage ordinary Members only |
| Member | Team aggregates and detailed metrics/sources assigned to that Member; no raw payloads, user directory, collection status, or writes |
| Pending/inactive | No protected data access |

These are application-enforced parameterized SQL filters, not PostgreSQL Row
Level Security. Database credentials with direct SQL access can bypass them;
restrict database access to the application/operator. The operator verified Google login in production.
The role table describes service capabilities. The production UI exposes a subset,
and creating organisations or teams requires the database operator.

## Continuous integration

Every push and pull request runs the `checks` job in [CI](.github/workflows/ci.yml)
on Ubuntu with Python 3.12 and a temporary PostgreSQL 17 service. It scans Git
history with Gitleaks, checks dependencies with `pip check`, compiles Python,
runs the full pytest suite including tenant isolation, and audits the installed
packages with `pip-audit`. Failures block success. No repository secrets are
required. CD runs separately on successful main push workflow completion.

## Tests

Provider collector tests use mocked HTTP responses and need no network. The
PostgreSQL integration tests require `TEST_DATABASE_URL` pointing to an
isolated database whose name contains `test` as a separate component (for
example, `team_data_hub_test`). They create and remove only a uniquely named
temporary schema inside that database. PostgreSQL-specific tests are never
substituted with SQLite.

```powershell
$env:TEST_DATABASE_URL = "postgresql+psycopg://user:password@localhost:5432/team_data_hub_test"
.\.venv\Scripts\python.exe -m pytest tests -q
.\.venv\Scripts\python.exe -m compileall -q app tests
.\.venv\Scripts\python.exe -m pip check
```

The placeholder credentials above are examples only. Use local credentials
only; never commit `.env` or Streamlit secrets. If the Windows host cannot
connect to PostgreSQL because `libpq` is unavailable or blocked, run the full
test suite using the disposable Linux runner below. This run installs directly
from `requirements.txt`; the Linux marker supplies Psycopg's binary extra.

```powershell
$network = "team-data-hub-test"
$db = "team-data-hub-test-db"
docker network create $network
docker run --detach --name $db --network $network `
  -e POSTGRES_DB=team_data_hub_test `
  -e POSTGRES_HOST_AUTH_METHOD=trust postgres:17-alpine
for ($attempt = 0; $attempt -lt 30; $attempt++) {
  docker exec $db pg_isready -U postgres -d team_data_hub_test
  if ($LASTEXITCODE -eq 0) { break }
  Start-Sleep -Seconds 2
}
$mount = "type=bind,source=$($PWD.Path),target=/workspace"
docker run --rm --network $network --mount $mount --workdir /workspace `
  -e TEST_DATABASE_URL=postgresql+psycopg://postgres@team-data-hub-test-db:5432/team_data_hub_test `
  python:3.12-slim sh -c "python -m pip install -r requirements.txt && python -m pip check && python -m pytest tests -q"
docker stop $db
docker rm $db
docker network rm $network
```

The PostgreSQL container has no published host port and uses trust
authentication only on its temporary isolated Docker network. Remove the named
test container/network if a command is interrupted. PostgreSQL-specific tests
are never substituted with SQLite.

## Project layout

- `app/`: Application package and database engine setup.
- `app/collectors/`: Provider request clients.
- `app/processing/`: Independently testable provider transformations.
- `app/collect.py`: Six-hour collection orchestration and executable entry point.
- `app/retention.py`: Executable daily raw-payload cleanup.
- `app/auth/`: Google identity validation, database-backed access policy,
  scoped reads/writes, and one-time first-Admin bootstrap.
- `streamlit_app.py`: OIDC sign-in, account management and role-based dashboard.
- `.streamlit/secrets.example.toml`: Placeholder-only local OIDC config.
- `sql/`: Plain PostgreSQL schema, synthetic seed data, and example queries.
- `tests/`: Mocked provider/processing tests and PostgreSQL integration tests.
- `docs/architecture.md`: Architecture, relational model, and design notes.
- `docs/decision-log.md`: Decisions and trade-offs.
- `docs/ai-working-log.md`: Verified setup issues, fixes, and work history.

See [docs/architecture.md](docs/architecture.md) for the architecture and
database design.
