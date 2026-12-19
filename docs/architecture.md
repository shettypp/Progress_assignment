# Architecture and data model

## System overview

The project is a modular monolith: one Python application with clear,
independently testable boundaries. Provider request clients, raw storage,
provider-specific processing, collection orchestration, and retention cleanup
are implemented. Authentication, authorization, presentation, scheduling, and
deployment remain for later stages.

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
        Auth[Google OIDC and authorization]
        UI[Streamlit presentation]
        DBConfig[SQLAlchemy Core database access]

        Orchestrator --> Collectors
        Collectors --> Raw
        Raw --> Processing
        Processing --> Metrics
        Retention --> Raw
        UI --> Auth
        Auth --> DBConfig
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
3. `users` stores a unique OIDC subject and a `pending` or `active` status.
   First-login pending users have no role or organization/team scope and are
   excluded from data access. An active admin has no organization/team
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
will still need to enforce what each role can read and change.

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
consistency; application queries and authorization must also enforce the
active-user and member-scope rules. Admin and Manager policies are likewise
enforced by the future authorization layer, not by sign-in alone.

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

Metric rows represent snapshots. Consumers should select the latest observation
per source and metric before aggregating current team totals; summing every
historical snapshot would double-count repeated observations.

`sql/002_seed.sql` contains two fictional organizations, three teams, users
covering all roles and scopes, the three providers, sample repositories,
packages and topics, successful and failed collection attempts, and synthetic
raw/processed examples. Seed payloads carry an explicit `synthetic` marker and
notice; they are not API responses.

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
user email, source identity within a team, collection attempt identity, and
metric idempotency. Additional indexes support:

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
independently callable and use standard-library HTTP/logging plus explicit
SQLAlchemy Core persistence. Plain SQL schema and seed files make database
changes straightforward to discuss in an interview. No schema migration was
needed for Stage 4 because numeric values, JSONB dimensions, traceability, and
the metric retry constraint already support the outputs.

`app/db.py` reads `DATABASE_URL`; credentials are not hardcoded. The commands
emit JSON summaries/log events suitable for collection by a future CloudWatch
log driver, but there is no CloudWatch integration or scheduler yet. Google
OIDC, role enforcement, Streamlit screens, GitHub Actions, and AWS
infrastructure remain deferred.
