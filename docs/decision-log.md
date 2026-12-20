# Decision log

## 2026-12-19 — Stage 1: Defer application design

- **Decision:** Complete repository initialization only; wait for the next
  instruction before choosing a stack or implementing application behavior.
- **Reason:** The assignment requirements and technology choices have not yet
  been provided.
- **Status:** In effect.

## 2026-12-19 — Stage 2: PostgreSQL modular monolith foundation

- **Decision:** Use a modular monolith with separate collection, processing,
  authentication, database, and presentation boundaries.
- **Trade-off:** One deployable application is easier for a single developer
  to explain, test, and operate than independently deployed microservices.
- **Decision:** Use PostgreSQL, SQLAlchemy Core, parameterized SQL, and plain
  SQL schema/seed files. PostgreSQL JSONB and composite foreign keys enforce
  the required relationships directly in the database.
- **Stage 2 dependency decision (superseded in Stage 5):** Psycopg 3 was
  initially kept without its binary extra because this Windows environment's
  Application Control blocked the bundled DLL; direct connections therefore
  required system `libpq`.
- **Rejected alternative:** SQLite is not used as a substitute for PostgreSQL;
  it does not exercise the JSONB and PostgreSQL constraint behavior required
  by this stage.
- **Test boundary:** One database-engine configuration unit test uses an
  in-memory SQLite URL because it does not test schema behavior. All
  PostgreSQL-specific integration checks require PostgreSQL and are never run
  against SQLite.
- **Decision:** Give each source and metric a stable text key. Keep organization
  and team scope on source, collection, raw, and metric rows where composite
  foreign keys can validate it.
- **Decision:** Make administrators global by storing no organization/team
  membership. Managers and members must have both. A tracked source's optional
  assigned user must belong to its own team.
- **Decision:** Make metric retries idempotent with a unique key on source,
  metric name, and observation timestamp. Run attempts are separately recorded
  with an idempotency key and attempt number.
- **Decision:** Label seed records as synthetic and retain the original
  response separately from derived metrics. PyPI downloads and Hacker News
  mentions remain ecosystem signals, not measured employee AI adoption.
- **Indexing:** Add indexes for team/source lookup, collection history, raw
  record traceability, and team metric time-series queries. At larger volumes,
  reassess actual query plans; consider indexes for metric-name filters,
  JSONB containment, partial active-source lookup, or time partitioning.
- **Test approach:** PostgreSQL integration tests use a unique temporary schema
  inside an explicitly named test database and drop only that schema. They
  must not target a production database. No PostgreSQL server or running Docker
  engine was available in the inspected environment, so those tests cannot be
  executed here.
- **Scope:** Collectors, metric-processing behavior, Google OIDC, authorization
  enforcement, Streamlit UI, and AWS deployment are deferred.

## 2026-12-19 — Full assignment Stage 1 planning (proposals pending)

These were the initial proposals. The user-confirmed choices and any remaining
open inputs are recorded in the later Stage 3 decision below.

### Open questions and proposed assumptions

| Topic | Proposed working assumption | Confirm before |
|---|---|---|
| Meaning of AI adoption | Treat provider data as engineering/ecosystem signals, never proof that an employee used AI. | Choosing metric names or presenting adoption claims |
| Provider scope | Use GitHub REST API, PyPI Stats, and Hacker News Algolia as three distinct sources; record the exact endpoints, attribution, and rate limits during collector design. | Implementing collectors |
| Collection and retention | Start with daily collection, retain raw responses for a documented short demo period, and make retries idempotent. Exact retention remains open. | Creating collection schedules or retention jobs |
| Role boundaries | Admin is global; Manager belongs to one team and can manage/view that team's sources and activity; Member sees team aggregates and their own assigned/detail data only. | Implementing authorization |
| Account provisioning | Use Google OIDC; do not grant roles from an email claim alone. Admin provisions or approves organization/team/role membership. | Implementing sign-in |
| Scale and performance | Plan for 3,000 registered users, about 300 daily active users, and about 10 concurrent sessions; use these as stated assumptions, not measured capacity. | Load/performance claims |
| Cloud and budget | Prefer the cloud account Prajna can access with the least setup and available credits; use one managed PostgreSQL service and one low-cost managed app/compute service. No provider/SKU is selected yet. | Provisioning or estimating concrete costs |
| Live demo access | Use synthetic data and separate seeded demo roles; keep the deployed URL and test access available for 14 days if the chosen plan permits. | Publishing the app or credentials |
| SQL migration approach | Keep the current plain SQL schema for the small assignment unless rollback/versioning requirements justify introducing Alembic. | Adding future schema changes |
| External API/library behavior | Verify provider endpoints, limits/terms, Streamlit `st.login` support/version, cloud pricing, and security-scan actions against official documentation before implementation. | Pinning dependencies, deployment, or cost estimates |

### Questions for the hiring contact

1. Should the dashboard explicitly describe GitHub, PyPI, and Hacker News data
   as ecosystem/engineering proxies rather than actual AI-tool adoption, and
   are those three providers acceptable?
2. What is the intended access policy: may any Google account sign in, or must
   accounts be allowlisted/provisioned? Who assigns an account's organization,
   team, and role?
3. Should Managers be restricted to exactly one team, and should Members see
   only their own detailed activity plus team-level aggregates?
4. Is a specific cloud/provider or managed service required, and is there a
   spend ceiling beyond available student/free credits for the 14-day demo?
5. Are daily collection and synthetic-only demo records acceptable, or are
   there required metrics, history/retention, or API-access expectations?

### Proposed decision-log record for each confirmed choice

- **Question / requirement:**
- **Evidence or stakeholder answer:**
- **Decision and date:**
- **Alternatives considered:**
- **Trade-off / reason this fits one-developer delivery:**
- **Impact on scope, cost, privacy, and tests:**
- **Status:** proposed / confirmed / superseded

## 2026-12-19 — Stage 3: Confirmed scope and provider verification

- **Confirmed by Prajna:** Each Manager owns exactly one team. Members may see
  team aggregates and their own assigned items, but not another member's
  detailed items.
- **Confirmed by Prajna:** First Google login creates a pending user with no
  data scope; an Admin assigns organization, team, and role before access.
  The schema now stores a unique OIDC subject and allows only pending users to
  have no role/scope.
- **Confirmed by Prajna:** Collect once per day; use synthetic seed data.
  Expire raw JSON payloads after 30 days.
- **Retention trade-off:** Processed metrics have a foreign key to raw records.
  To satisfy both 30-day payload retention and traceability, expiry clears the
  JSON payload but keeps a metadata tombstone. The purge function is implemented;
  a daily scheduler still needs to call it.
- **Confirmed environment:** Windows PowerShell 5.1. Hours remaining, chosen
  cloud, and credits/free-tier allowance remain unfilled placeholders. No cloud
  decision or cost estimate is asserted here.
- **GitHub verification:** The
  [official REST API rate-limit documentation](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api)
  documents 60 requests/hour unauthenticated and generally 5,000/hour
  authenticated. A live `GET https://api.github.com/repos/python/cpython`
  returned HTTP 200 with `X-RateLimit-Limit: 60` and
  `X-RateLimit-Remaining: 58` at verification time. The collector uses
  `GET /repos/{owner}/{repo}`, optionally authenticated with `GITHUB_TOKEN`.
- **PyPI Stats verification:** The
  [PyPI Stats API documentation](https://pypistats.org/api/)
  documents `/api/packages/<package>/recent`, daily-updated stats, 180-day
  time-series retention, and IP-based rate limiting; it does not promise a
  fixed numeric window. A live request for `requests` recent daily downloads
  returned HTTP 200 and response headers advertised limit 60, remaining 53,
  and a reset timestamp. This single response is an observation, not a
  guaranteed quota. Collect at most once daily per package and honor 429.
- **Hacker News Algolia verification:** A live
  `GET https://hn.algolia.com/api/v1/search?query=python&tags=story&hitsPerPage=1`
  and a live query using `numericFilters=created_at_i>=1700000000` both
  returned HTTP 200. No numeric rate-limit header was present, and no numeric
  quota was found in the
  [Algolia HN Search repository](https://github.com/algolia/hn-search), which
  GitHub marks archived on 2026-02-10. Do not interpret that as unlimited;
  keep requests low-frequency and surface 429/retry metadata. The separate
  official Firebase Hacker News API's rate-limit statement does not apply to
  this Algolia endpoint.
- **Implementation:** Added independent GET clients, input validation,
  parameterized JSONB raw storage with retry idempotency, and a 30-day payload
  expiry operation. No automatic retries or scheduler are included; callers
  must record failure and honor provider backoff rather than retry blindly.
- **Tests:** A disposable local PostgreSQL 17 container and isolated Python
  runner applied the schema and seed scripts. The first run exposed a broken
  SQL test-script splitter and PostgreSQL's reserved `current_user` identifier;
  both were fixed. The final PostgreSQL-backed run passed all 18 tests; the
  local Windows Python run passed all non-PostgreSQL tests and skipped only
  PostgreSQL integration tests when no `TEST_DATABASE_URL` was set.

## 2026-12-19 — Stage 4: Processing and collection orchestration

- **Cadence update:** This six-hour requested schedule supersedes the earlier
  daily collection cadence recorded for Stage 3. PyPI still updates its
  aggregate counts once per day.
- **Provider evidence:** Read the live GitHub repository JSON, PyPI Stats
  `recent` response, HN Algolia story-search response, and PyPI's published API
  documentation. GitHub has numeric `stargazers_count`, `forks_count`,
  `open_issues_count`, and ISO `pushed_at`; the issue count can include pull
  requests. PyPI's unfiltered `recent` endpoint returns `last_day`, `last_week`,
  and `last_month` in one response. HN returns a bounded `hits` list containing
  `points` and `num_comments`; `nbHits` can be non-exhaustive.
- **Decision:** Preserve each complete provider response as JSONB before
  transformation. Run one transaction per source for all its metric writes;
  a failed transformation leaves raw evidence but no partial metric batch.
- **Decision:** Reuse the schema's numeric `metric_value`, JSONB `dimensions`,
  raw-data foreign key, and unique `(source_id, metric_name, observed_at)`
  constraint. No migration is required. GitHub `pushed_at` is validated and
  kept in dimensions because the metric value is numeric.
- **Decision:** Give each source a UTC six-hour observation slot. Attempts in
  the same slot get distinct collection-run attempts but the same metric
  observation timestamp. `ON CONFLICT DO NOTHING` makes retry writes
  idempotent and preserves the first metric and raw link; a later slot is a
  genuinely new observation.
- **Decision:** Retry connection failures and HTTP 408/429/500/502/503/504 at
  most three times. Honor `Retry-After` or rate-reset metadata up to a
  60-second in-process wait budget; defer longer waits to a later job rather
  than violate provider backoff. Do not retry permanent client errors.
- **Decision:** Use Python modules (`python -m app.collect` and
  `python -m app.retention`) and standard logging/JSON output. A scheduler
  should invoke collection every six hours and retention once daily, but
  managed scheduling is deferred to cloud deployment.
- **Rejected alternatives:** Three separate PyPI period requests (the
  unfiltered documented response supplies all three windows), adding Celery or
  a queue (unnecessary for a single small scheduled job), changing the schema
  to store timestamps in numeric metrics, and overwriting a conflicting metric
  during retries.
- **Known weaknesses:** PyPI updates daily, so six-hour collection can save
  identical values in separate time slots and current dashboards must select
  the latest observation. HN only aggregates retrieved hits and may be
  incomplete; missing per-hit counts fail processing rather than being
  invented. A provider outage can leave old metrics as the latest visible
  values unless the presentation layer marks staleness. A forced exit or
  database failure during run finalization can leave a run in `running`;
  there is no stale-run cleanup yet.

## 2026-12-19 — Stage 5: Google OIDC and tenant authorization

- **Authentication evidence:** Verified the current official
  [Streamlit authentication guide](https://docs.streamlit.io/develop/concepts/connections/authentication),
  [`st.login`](https://docs.streamlit.io/develop/api-reference/user/st.login),
  [`st.user`](https://docs.streamlit.io/develop/api-reference/user/st.user),
  and [Google OpenID Connect documentation](https://developers.google.com/identity/openid-connect/openid-connect).
  Installed and checked Streamlit 1.68.0 and Authlib 1.9.12; Streamlit's
  `auth` extra is declared in requirements. Real Google sign-in was not run
  because it requires OAuth client setup by Prajna.
- **Decision:** Use Streamlit-native OIDC and only accept its logged-in user
  claims. Validate the single configured Google issuer, stable subject,
  verified email, and token issue/expiry timestamps. Streamlit/Authlib performs
  OIDC protocol and signature validation. The app does not decode tokens or
  trust email addresses, submitted IDs, session-state roles, or role claims.
- **Identity trade-off:** Keep `oidc_subject` as the unique database identity
  and explicitly accept only Google's issuer. This avoids a subject migration
  now; supporting another issuer later requires an issuer/subject composite
  identity migration. Do not link a new subject by matching email.
- **Provisioning:** First sign-in inserts a scope-free `pending` account.
  Admin assigns roles/scopes after approval. No domain-based role assignment
  or shared assessor password is used. The first Admin requires an already
  pending Google identity, explicit `--confirm`, no active Admin, and a
  transaction-level PostgreSQL advisory lock.
- **Authorization:** Reload account status, role, organization, and team from
  PostgreSQL for each service operation. Central parameterized query functions
  enforce Admin global scope, Manager single-team scope, and Member detail
  scope limited to assigned sources plus team-level aggregates. Aggregates
  first select the latest observation per source/metric, avoiding historical
  snapshot double-counting. Raw payloads are Admin-only. Manager writes are
  limited to ordinary Members and sources inside their team. Role changes take
  effect on the next query.
- **Rejected alternatives:** Email-domain auto-grants and authentication-only
  gating (not safe authorization); custom OAuth callback/token handling
  (Streamlit provides supported native OIDC); PostgreSQL RLS (connection-pool
  identity setup adds complexity not warranted for this assignment); and
  password or query-parameter bypasses.
- **Migration:** Add `sql/003_inactive_users.sql` to allow `inactive` accounts
  while preserving role/scope consistency. No identity schema migration was
  needed because the app restricts its only issuer to Google.
- **Dependency reproducibility:** `requirements.txt` uses platform markers:
  Linux installs `psycopg[binary]` as part of the normal requirements install,
  while Windows installs pure Psycopg to avoid bypassing the host's
  Application Control. Windows direct database connections still need
  compatible `libpq`; the disposable Linux runner installs the manifest and
  runs the PostgreSQL suite. Stage 2's manually worked-around Linux runner
  failure is therefore resolved without CI/AWS manual post-install steps.
- **Tests and corrections:** The first host run found one test-helper argument
  collision (`email` supplied both positionally and as an override); fixed by
  merging claim overrides after constructing the baseline. The first complete
  Linux/PostgreSQL run passed 100 tests and failed three assertions that assumed
  only seed metrics, overlooking Stage 4's committed retry metric. Assertions
  were corrected to test scope membership and before/after counts instead of
  fixture order. The final Linux/PostgreSQL run passed 103 tests. Final
  Windows-host test results and checks are recorded in the AI working log.
- **Dependency install issue:** The first Windows `pip install -r
  requirements.txt` attempt timed out resolving `itsdangerous` because of a
  temporary PyPI DNS/network failure. A retry succeeded without changing
  Application Control or global Python.
- **Known limitations:** Real OIDC callback/configuration, full dashboard,
  CI/CD, cloud secrets, MFA, audit events, PostgreSQL RLS, and cloud deployment
  remain unverified or deferred. Database credentials with direct SQL access
  can bypass application-enforced filtering and must be restricted.
## 2026-12-20 - Stage 6 dashboard

- Use the existing scoped reads and writes. Only admins and managers read run
  status. Members see completion times linked to their assigned metrics,
  which can omit successful retries that produced no new observations.
- Warn after 12 hours (two six-hour slots). Check each latest series and the
  oldest contributor to each team total. Flag synthetic contributions.

## 2026-12-20 - Stage 7 continuous integration

- One read-only checks job gates future deployment. Use a disposable PostgreSQL
  17 service and require the test URL because the fixture skips when it is absent.
- Scan full Git history with redacted Gitleaks output. Install pip-audit
  separately so the audit covers the exact project environment tested.

## 2026-12-20 - Stage 8A planning

- Reuse one public subnet and plan two private DB subnets. Keep temporary
  provisioning, runtime and branch-bound deployment permissions separate.
  Load only provider definitions from the demo seed to preserve admin bootstrap.

## Stage 8B preparation

- Use an MFA role profile, RDS-managed master secret and separately controlled
  app parameters. Default to read-only checks and preserve a partial-run ledger.
  See docs/stage-8b.md for the updated IAM setup and teardown.

## 2026-12-20 - Stage 8B partial provisioning recovery

- Stop at the unconfirmed CreateDBSubnetGroup request. Preserve the original
  ledger and launch token. The ordinary preflight rejects an existing ledger
  and overlapping resources by design. Do not clear those safeguards.
- Read-only reconciliation in ap-south-2 confirmed one local-only route table,
  two associations, two available private subnets in 2a and 2b in the target
  VPC, and the intended web and database groups. No matching DB subnet group,
  DB instance, project-tagged EC2 instance or app log group was found.
- The requested team-data-hub name meets the documented naming rules. The
  rejected value remains unknown. Obtain the redacted CloudTrail errorMessage
  and requestParameters before deciding on any change to names, IAM or timing.
- For a separately authorized recovery, validate IDs, ownership, tags, routes,
  rules and live state under a single-run lock. Reuse matching resources,
  abort on drift and create only confirmed missing resources. Start with the
  DB subnet group, verify membership and readiness, then reconcile each later
  step. Preserve the EC2 client token for identical launch parameters.

## 2026-12-20 - Guarded Stage 8B recovery

- The owner supplied the CreateDBSubnetGroup CloudTrail message, "Missing
  necessary credentials. Please check UsingWithRDS.IAM.ServiceLinkedRoles.html".
  This identifies the RDS service-linked credentials issue. Keep the verified
  subnet configuration and name. The owner manually created AWSServiceRoleForRDS
  with AmazonRDSServiceRolePolicy through IAM. Neither CLI profile could
  independently inspect that role. The actual write remains untested.
- Limit recovery to the original network-complete ledger boundary. Verify live
  ownership and exact configuration, preserve the original EC2 client token,
  and exclusively create a separate local journal only on explicit confirmation.
  Stop on drift, a prior recovery or existing downstream resources. The original
  wrapper discarded the actionable AWS message. Retain a sanitized first
  service error line and suppress raw CLI output and command arguments.

## 2026-12-20 - Stage 8B infrastructure verified

- The owner reported successful recovery. The recovery ledger ends with
  ready=true, and read-only checks in ap-south-2 confirmed the intended
  resources. Preserve both ledgers and do not repeat provisioning.
- One running t3.small in 2a passed system, instance and attached EBS checks.
  Its 16 GiB gp3 volume is encrypted. IMDSv2 is required, the runtime
  profile is attached and SSM reported Online and connected.
- PostgreSQL 17.12 is available on a private Single-AZ db.t4g.micro in 2a,
  with 20 GiB encrypted gp3, an active managed secret and one-day backups.
  Both DB subnets are active in the complete subnet group across 2a and 2b.
  The private table has only a local route. The web group permits public
  80/443 and database ingress permits 5432 only from that web group.
- Application deployment remains pending. See [Stage 8C](stage-8c.md).
  Recheck the non-elastic address before DNS setup. No public address,
  database endpoint or account-specific resource IDs are recorded here.

## 2026-12-20 - Stage 8C server preparation boundary

- Use SSM on the existing instance only. The DuckDNS A record matched EC2.
  The node was online and connected. The CLI operator lacked SendCommand
  access. Use an already authorized Console operator without changing IAM
  or SSH. Keep the instance-specific script outside Git.
- Prepare a dedicated non-login service account, /opt/team-data-hub/app and
  a Python 3.12 virtual environment alongside system Python. Require a
  successful invocation and host checks before marking installation complete.
  Defer the release, database, secrets, HTTPS and application services.

## 2026-12-20 - Stage 8C first release

- Use a manual SSM session. Gate the first checkout on the exact successful
  main push SHA and check Git HEAD again after cloning. Keep code root-owned
  so the service user cannot replace operator scripts.
- Require verified RDS TLS for the owner and application. Use the existing
  production initializer, a non-owner login with table and column grants,
  interactive password prompts and existing SecureString paths. Never run
  the synthetic seed. Keep the Streamlit auth file in its private runtime
  directory. Use the existing advisory-lock bootstrap only for a verified ID.
- Use a digest-checked Caddy binary, loopback Streamlit and persistent UTC
  timers. Write only fixed lifecycle events and numeric job summaries to
  existing CloudWatch streams under host-*. This avoids a new agent or IAM
  grants. See [release instructions](stage-8c-release.md).

### Stage 8C continuation through browser Session Manager

- Use the existing interactive channel and a pinned fast-forward after CI.
  No IAM expansion, shell command grant, database initialization or owner
  login. The deployment document is absent. Defer unattended delivery until
  live deployment and explicit IAM approval.
- Validate OAuth before starting services. Confirm the exact Google email
  twice and use the existing locked bootstrap. Keep Manager source setup
  interactive. Gate timers on successful jobs and recent processed data.

### Stage 8C database check diagnosis

- The operator reported a successful fast-forward to fd695de and correct
  DNS followed by a generic check ValueError. Existing SecureStrings alone
  do not verify the parsed configuration or PostgreSQL session. The failing
  condition remains unknown. Keep TLS, IAM and database state unchanged.
- Split the combined validations into fixed codes. The diagnostic runs
  only the database checks and skips CloudWatch writes. Normal checks
  still require log delivery. Never forward library exception text.

### Stage 8C connection isolation

- The operator corrected URL_HOST in the database SecureString. The next
  8150e03 diagnostic stopped at DB_CONNECT. Authentication remains unproven.
- Compare the endpoint exactly before connecting. Probe DNS, TCP and the
  PostgreSQL TLS handshake with CA and hostname verification, then use the
  existing driver settings. Report fixed labels and available SQLSTATE only.
  A well-formed but incorrect password encoding can mimic a stale password.
- Only after confirming a rejected credential, use owner psql with verify-full
  and interactive \password tdh_app, then synchronize the application
  SecureString. Preserve the database, role grants, IAM and TLS settings.

### Stage 8C production and Stage 8D delivery
- Operator verified the public DuckDNS dashboard, Google sign-in, pending
  denial, Admin and Manager assignment, GitHub, PyPI and Hacker News sources,
  three sources collected with zero failures and nine metrics, successful
  retention, both timers active and enabled, and a populated dashboard.
- Correcting the RDS endpoint resolved URL_HOST. DB_CONNECT followed.
  The operator reports password encoding and authentication problems resolved.
  Subsequent collection confirms working access. The exact credential repair
  and SQLSTATE were not supplied. No password reset is inferred.
- Approved the restricted OIDC role, fixed SSM document and single-stream
  receipt. Require a successful current main push, automatic rollback and
  matching health receipt. See [Stage 8D](stage-8d.md). Live CD pending.

### Stage 8D Console activation

- The administrator reported CloudShell blocked by account verification.
  Preserve that environment and use Console setup from 15247f6. Reuse a
  matching provider and document. Preserve November resources and all
  existing roles. No additional access or long-lived credentials.
- CI passed at 15247f6 but CD skipped. Require an executed deployment,
  matching SHA receipt, SSM success and live checks before sign-off.

## 20 December 2026 | Delivery confirmed and submission review

This closing record supersedes earlier planning assumptions. Questions above
were explored with AI and the operator. No hiring-team response is assumed.

| Decision question | Final choice and consequence |
|---|---|
| What can we claim? | Three independent public providers support repository and ecosystem comparisons. Individual AI adoption would require consented first-party evidence. Staleness warnings help prevent decisions on missing updates. |
| Who owns access? | Google verifies identity. Admin approves global or scoped access, Manager owns one team and Member has assigned detail and team aggregates. Pending access defaults to denial. Service checks avoid a second policy stack, at the cost of relying on every query to enforce scope. |
| What should one person operate? | One Streamlit codebase and systemd jobs share managed PostgreSQL. JSONB preserves input, relational metrics support joins, and six-hour slots bound duplicate observations. Expire raw payloads after 30 days. A single host and Single-AZ database trade availability for cost and simplicity. |
| How is delivery proven? | After Console activation, CI #10 attempt 2 succeeded and CD #3 executed for 92065e6. Independently matched its SHA to the CloudWatch receipt, SSM Success and HTTPS 200. The deploy job took 24 seconds. See [evaluation](evaluation.md). |
| What remains uncertain? | Plan around 3,000 registrations and 10 concurrent sessions. See [cost and maintenance](operations.md). Load, restore, assessor access, live Member and timer-triggered execution are unverified. Confirm a budget alert in Console because ViewBudget was denied. |

The final local run passed 164 tests and skipped 25 PostgreSQL cases. Initial
unscoped discovery hit an unreadable ignored validator directory. Scoping
discovery to tests fixed collection. The separate CI database step passed.
Submission includes the [camera script and checklist](submission.md). Part B
is reserved for a change request from the hiring team.
