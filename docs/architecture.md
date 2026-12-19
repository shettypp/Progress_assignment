# Architecture and data model

## System overview

The project is a modular monolith: one Python application with clear,
independently testable boundaries. Provider request clients and raw storage
exist; metric processing, authentication, authorization, presentation, and
deployment behavior remain for later stages.

```mermaid
flowchart LR
    GitHub[GitHub REST API]
    PyPI[PyPI Stats]
    HN[Hacker News Algolia API]

    subgraph App[Team Data Hub modular monolith]
        Collectors[Collectors]
        Raw[(Raw response storage)]
        Processing[Metric processing]
        Metrics[(Processed metrics)]
        Auth[Google OIDC and authorization]
        UI[Streamlit presentation]
        DBConfig[SQLAlchemy Core database access]

        Collectors --> Raw
        Raw --> Processing
        Processing --> Metrics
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
`(source_id, metric_name, observed_at)`. A later collector/processor can use
PostgreSQL `INSERT ... ON CONFLICT` to avoid duplicate observations on retries.
Each raw response remains tied to its collection attempt for traceability.
Raw inserts are idempotent on collection run, source, and provider record key.
`app/storage.py` exposes an expiry operation; a later daily scheduler must call
it to enforce the configured retention policy.

Members may view team aggregates, but source-level details are restricted to
sources assigned to that member. The database enforces source-to-user team
consistency; application queries and authorization must also enforce the
active-user and member-scope rules. Admin and Manager policies are likewise
enforced by the future authorization layer, not by sign-in alone.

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

Initial planning assumptions (not measured capacity targets): fewer than 10
organizations, 100 teams, and 1,000 users; daily collection; and up to roughly
100,000 processed observations per year. A single PostgreSQL database is
sufficient for this take-home and a small initial deployment. Revisit these
assumptions using measured collection volume and query plans before scaling.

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
frameworks that one developer must operate. Each future component can be tested
independently while sharing one database and deployment unit. Plain SQL schema
and seed files make database changes straightforward to discuss in an
interview.

`app/db.py` only creates an engine from `DATABASE_URL`; credentials are not
hardcoded. Provider request clients and raw storage are implemented, but no
daily scheduler or metric-processing logic exists yet. Google OIDC, role
enforcement, Streamlit screens, GitHub Actions, and AWS infrastructure remain
deferred.
