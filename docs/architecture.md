# Architecture and data model

## System overview

The project is a modular monolith: one Python application with clear,
independently testable boundaries. Provider request clients, raw storage,
provider-specific processing, collection orchestration, retention cleanup,
Google OIDC identity handling, database-backed authorization, and scoped
service functions are implemented. The Streamlit UI is currently only a
sign-in and pending-account approval interface; the dashboard, scheduler,
CI/CD, and deployment remain future work.

```mermaid
flowchart LR
    GitHub[GitHub REST API]
    PyPI[PyPI Stats]
    HN[Hacker News Algolia API]

    subgraph App[Team Data Hub modular monolith]
        Collectors[Provider collectors]
        Raw[(Raw response storage)]
        Processing[Provider metric processing]
        Orchestrator[Six-hour collection job]
        Metrics[(Processed metrics)]
        Retention[Daily retention command]
        Auth[Google OIDC identity]
        Policy[Role and tenant policy]
        DataAccess[Scoped SQL data access]
        UI[Minimal Streamlit sign-in]
        DBConfig[SQLAlchemy Core database access]

        Orchestrator --> Collectors
        Collectors --> Raw
        Raw --> Processing
        Processing --> Metrics
        Retention --> Raw
        UI --> Auth
        Auth --> DBConfig
        UI --> Policy
        Policy --> DataAccess
        DataAccess --> DBConfig
        Collectors --> DBConfig
        Processing --> DBConfig
    end

    PostgreSQL[(PostgreSQL)]
    GitHub --> Collectors
    PyPI --> Collectors
    HN --> Collectors
    DBConfig --> PostgreSQL
```

External package downloads and Hacker News engagement are ecosystem signals.
They must not be interpreted as actual employee AI adoption. GitHub activity is
also engineering activity, not proof of AI tool usage.

## Relational model

The schema in `sql/001_schema.sql` defines eight tables:

1. `organizations` owns `teams`.
2. `teams` belongs to one organization and owns team-scoped users and sources.
3. `users` stores a unique OIDC subject and a `pending`, `active`, or
   `inactive` status. Migration `sql/003_inactive_users.sql` adds the inactive
   state while retaining scope consistency checks. First-login pending users
   have no role or organization/team scope and are excluded from data access.
   An active admin has no organization/team
   assignment and has global application scope. Active Managers and Members
   have exactly one team in their organization.
4. `providers` catalogs GitHub REST API, PyPI Stats, and Hacker News Algolia.
5. `tracked_sources` belongs to one team and provider. `assigned_user_id` is
   optional; when present, a composite foreign key requires that user to belong
   to the same organization and team.
6. `collection_runs` records provider/team scope, idempotency key and attempt,
   start/finish times, status, counts, and failure details.
7. `raw_data` stores the original response as PostgreSQL `JSONB`. Payload JSON
   expires after 30 days; expiration clears the payload but leaves a
   traceability tombstone (scope, source, run, key, and timestamps) so metrics
   can continue referencing the raw record. Composite
   foreign keys require its source and collection run to share the same
   organization, team, and provider.
8. `processed_metrics` stores normalized values and time-aware observation
   times. A composite foreign key requires its raw record, source, organization,
   and team to agree.

All timestamps use `TIMESTAMPTZ`. Scope consistency is protected by database
constraints rather than relying only on application checks. Global admin scope
is represented by null organization/team columns; application authorization
enforces what each role can read and change.

Metric retry idempotency is enforced by uniqueness on
`(source_id, metric_name, observed_at)` and `INSERT ... ON CONFLICT DO NOTHING`.
Collection assigns observations to a UTC six-hour slot. A retry in the same
slot creates a new run attempt but reuses the observation timestamp, so an
already persisted metric is not duplicated or overwritten. A later slot is a
new observation. Each raw response remains tied to its collection attempt for
traceability.

The collection job creates one `collection_runs` row per enabled source. Raw
JSON is committed before transformations begin. Metrics for a source are
written in one transaction, so a failed batch rolls back completely while the
raw response remains available for diagnosis or reprocessing. Each source is
isolated: a provider or validation failure is recorded and does not stop other
sources. The daily `app.retention` command calls the existing expiration
operation, clearing payload JSON while preserving metadata tombstones and
processed-metric foreign keys. A forced process exit or database outage during
finalization can leave a run marked `running`; a stale-run reconciler is not
implemented yet.

Transient connection errors and selected HTTP responses (408, 429, 500, 502,
503, and 504) receive at most three attempts. A provider `Retry-After` or rate
reset is honored when it is within a 60-second in-process wait budget; longer
delays are deferred to a later scheduled run, never retried early. Permanent
client errors are not retried. Requests time out after 15 seconds. The
deployed scheduler is not implemented; deployment should invoke collection
every six hours and retention cleanup daily.

Provider transformations validate required counts as nonnegative integers;
booleans, nulls, missing fields, and malformed structures are rejected rather
than silently converted to zero. A missing/null GitHub `pushed_at` is allowed
because it is optional metadata; when present it must be timezone-aware and is
stored in metric dimensions. PyPI's `recent` response normally contains all
three rolling windows; each count is required. HN `hits` is required, while
`nbHits` is optional metadata and is omitted when absent/null; totals are based
only on retrieved hits. For an empty but valid hit list, zero is a measured
sample result, not a fallback for unknown data.

Members may view team aggregates, but source-level details are restricted to
sources assigned to that member. The database enforces source-to-user team
consistency; application queries enforce the active-user and member-scope
rules. Admin and Manager policies are centralized in the authorization layer,
not inferred from sign-in alone.

Processed metric names are explicit ecosystem/engineering signals:

- GitHub: repository stars, forks, and `open_issues_count`. GitHub's open
  issue count may include pull requests. A valid `pushed_at` timestamp is kept
  in JSONB metric dimensions because the numeric metric column cannot hold a
  timestamp.
- PyPI Stats: downloads in the last day, week, and month. These are aggregate
  package downloads, not attributed to a team member or AI usage.
- HN Algolia: number of retrieved stories and summed points/comments across
  those retrieved hits. These are a bounded sample; `nbHits` is only retained
  as reported metadata because Algolia may mark the count as non-exhaustive.

Metric rows represent snapshots. The scoped aggregate query selects the latest
observation per source and metric before summing current team totals; summing
every historical snapshot would double-count repeated observations.

`sql/002_seed.sql` contains two fictional organizations, three teams, users
covering all roles and scopes, the three providers, sample repositories,
packages and topics, successful and failed collection attempts, and synthetic
raw/processed examples. Seed payloads carry an explicit `synthetic` marker and
notice; they are not API responses.

## Authentication and authorization

Streamlit's native OIDC flow handles Google sign-in (`st.login`, `st.user`,
`st.logout`). The application accepts only claims from the logged-in
`st.user` object, then validates the Google issuer
`https://accounts.google.com`, non-empty stable `sub`, verified email, and
integer `iat`/`exp` times. Streamlit/Authlib handles the OIDC protocol and
token-signature validation; the application does not decode tokens itself.
Because Google is the only allowed issuer, `oidc_subject` alone is the
database identity key; do not add another issuer without a migration and a
composite unique identity constraint.

An unknown verified subject is inserted as `pending`, with no role or tenant
scope. Email is never used to link a different subject or auto-assign a role.
An email already belonging to another subject raises an identity conflict for
manual administrator resolution. The app reloads status, role, organisation,
and team from PostgreSQL for every data operation; `st.session_state`, OIDC
email, and submitted identifiers are not authority.

| Role | Authorized scope |
|---|---|
| Admin | Global application scope; manage organisations, teams, user roles/status, and sources; view raw records and global collection status |
| Manager | Exactly one assigned organisation/team; team details, aggregates, member directory, sources, and collection status; manage ordinary Members and sources in that team |
| Member | Team-level aggregates plus detailed metrics and sources assigned to that Member; no raw payloads, user directory, collection status, or writes |
| Pending/inactive | No protected data access |

`app/auth/data_access.py` is the authorization boundary for reads and writes.
It builds SQL using fixed SQL fragments and bound parameters. Every non-admin
query adds the database account's organisation/team IDs; Member detail queries
also require `assigned_user_id` to equal the database account ID. Member
aggregate queries group only by metric name/unit and omit source/user
identifiers. Raw JSON is Admin-only. Managers can only manage ordinary Members
in their own team and cannot assign roles or move users; only Admin can change
roles or tenant membership. A database role change is observed on the next
service call without relying on a stale session value.

This is application-enforced filtering, not PostgreSQL Row Level Security.
RLS was rejected because connection-pool identity propagation and cleanup
would add risk and complexity for this assignment. A database credential with
direct SQL access can bypass application policy, so production database
credentials must be restricted to the application and trusted operators.
There is not yet a full admin audit log, MFA policy, or automated periodic
review of Google test users.

The first Admin is bootstrapped only after the intended owner has signed in
and become pending. `python -m app.auth.bootstrap --user-id <id> --confirm`
uses a PostgreSQL transaction advisory lock, verifies that no active Admin
exists, and promotes only an unscoped pending row. It has no default account,
email-domain rule, or unauthenticated application bypass. Subsequent
Admin/Manager/Member assessor accounts sign in with their own Google accounts
and receive database roles through the Admin interface; no Google passwords
are shared. OAuth client setup and live Google sign-in remain operator tasks.

The role services and identity adapter are tested with mocked verified claims
and a real PostgreSQL database. These tests establish application filtering
and constraint behavior; they do not prove Google Console configuration or a
real browser-based OIDC callback.

## Database choice and scale assumptions

PostgreSQL is selected because the requirements rely on JSONB raw responses,
composite foreign keys, transactional migrations, and timezone-aware
timestamps. SQLAlchemy Core keeps SQL explicit and parameterized; migrations
are plain SQL so the relational model is reviewable without an ORM migration
framework.

Planning assumptions (not measured capacity targets): 3,000 registered users,
about 300 daily active users, and about 10 concurrent sessions; fewer than 10
organizations and 100 teams; and about 20 actively tracked sources. Four
six-hour snapshots per source, with three metrics per source, produce about
88,000 processed metric rows per year. PyPI values may repeat between its daily
updates. A single PostgreSQL database is sufficient for this take-home and a
small initial deployment. Revisit the source-count estimate using measured
collection volume and query plans before scaling.

## Indexing

Unique constraints provide indexes for primary keys, organization/team names,
user email and OIDC subject, source identity within a team, collection attempt
identity, and metric idempotency. Additional indexes support:

- Active source lookup by organization and team.
- Collection history by team/provider and newest run.
- Raw response lookup by source and collection run.
- Team metric time-series reads by organization/team and observation time.
- Raw-to-processed traceability by raw record.

At larger volume, inspect `EXPLAIN (ANALYZE, BUFFERS)` against representative
queries before adding indexes. Possible follow-ups include a composite index
for frequent metric-name filters, a partial index for active sources, a GIN
index only if JSONB payload searches become common, or time partitioning for
large append-only raw/metric tables. These add write/storage cost and are not
included without a measured query need.

## Maintainability and later stages

This layout keeps boundaries visible without introducing microservices or
frameworks that one developer must operate. Collectors and processors are
independently callable; authorization and identity rules are small Python
modules around explicit SQLAlchemy Core queries. Plain SQL schema and seed
files make database changes straightforward to discuss in an interview.
Migration 003 is the only Stage 5 schema change and adds the explicit inactive
account state.

`app/db.py` reads `DATABASE_URL`; credentials are not hardcoded. The commands
emit JSON summaries/log events suitable for collection by a future CloudWatch
log driver, but there is no CloudWatch integration or scheduler yet. Linux
installs `psycopg[binary]` through the platform marker in `requirements.txt`;
Windows uses pure Psycopg and needs a compatible `libpq` for direct database
connections. If host policy blocks native libraries, the documented Docker
Linux runner installs the same manifest and exercises real PostgreSQL.
Google Cloud credentials, the full dashboard, GitHub Actions, and AWS
infrastructure remain deferred.
