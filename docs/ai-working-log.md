# AI working log

## 2026-12-19 — Workspace inspection and initialization

- Verified the working directory is `C:\Users\Prajna Shetty\team-data-hub`.
- Confirmed Git is already initialized; no commits or tracked project files
  existed at inspection time.
- Found the requested starter files present but empty; populated them with
  project setup notes and safe defaults.
- Checked local tool availability and versions; GitHub CLI was not found.
- Installed no software, added no application implementation, and created no
  cloud resources.

## 2026-12-19 — Stage 1 re-check

- Re-verified the current directory is `C:\Users\Prajna Shetty\team-data-hub`
  and confirmed Git is initialized there.
- Re-checked Python 3.12.10, pip 26.2.2, Git 2.56.0.windows.4, Docker 29.8.0,
  and AWS CLI 2.39.3. GitHub CLI is not installed or available on PATH.
- **Reported initial error:** PowerShell encountered a permission error when
  commands were run from `C:\Windows\System32`.
- **Correction:** Change the working directory to the project root before
  running project and Git commands. The current directory was verified as the
  project root before running this stage's checks.
- Confirmed the setup files and ignore rules are present. No dependencies or
  cloud resources were added, and application implementation remains deferred.

## 2026-12-19 — Stage 2: Schema and architecture

- Preserved the Stage 1 report of the initial PowerShell permission error from
  `C:\Windows\System32` and its correction: switch to the project directory
  before running project commands. This history was supplied by the user; it
  was not reproduced during Stage 2.
- Re-checked Python 3.12.10, pip 26.2.2, Git 2.56.0.windows.4, Docker CLI
  29.8.0, and AWS CLI 2.39.3. GitHub CLI is not on PATH.
- Confirmed pytest 9.2.0 is installed. SQLAlchemy, Psycopg, Streamlit, and
  PostgreSQL command-line/server tools were not found in the inspected Python
  environment/PATH.
- Docker CLI was present, but `docker info` could not connect to the Docker
  Desktop Linux engine pipe. No PostgreSQL server was detected.
- Added SQLAlchemy Core engine configuration, PostgreSQL tables and constraints,
  fictional and explicitly synthetic fixtures, query examples, database tests,
  requirements, and architecture/setup documentation.
- Integration tests are guarded by `TEST_DATABASE_URL`, require a separate
  `test` database-name component, and use a temporary schema that the fixture
  removes. PostgreSQL tests have not been run because no test server is
  available.
- The previous `pip show` command reported the expected missing Stage 2
  packages; the Docker daemon check also failed because its engine was not
  running. Git history lookup reported no commits, consistent with the
  repository's initial state. No privileged installation, cloud resource, or
  application feature implementation was performed.
- Created an ignored `.venv` with Python 3.12 and installed the declared
  SQLAlchemy, Psycopg, and pytest dependencies. This did not modify the global
  Python installation or Windows system directories.
- The first pytest collection failed because Windows Application Control
  blocked SQLAlchemy's compiled Cython DLL. Rebuilt SQLAlchemy from source with
  `DISABLE_SQLALCHEMY_CEXT=1`; imports then worked using its pure-Python
  implementation.
- A subsequent engine unit test initially failed because it expected the
  wrong SQLAlchemy representation for the SQLite in-memory URL. Corrected the
  assertion to `:memory:`. This test checks URL-based engine configuration
  only; it is not used as a PostgreSQL integration substitute.
- Psycopg's bundled binary extension was also blocked by Application Control,
  and system `libpq` was not present. Removed the binary extra from
  `requirements.txt` and uninstalled the blocked wheel. Actual PostgreSQL
  connections remain unavailable until PostgreSQL client/server libraries are
  installed or otherwise made available.
- Final verified tests: `python -m pytest -q` reported 2 passed and 5 skipped.
  The five skipped tests are PostgreSQL integration checks because
  `TEST_DATABASE_URL` and a PostgreSQL server are unavailable.
- Final verified checks: `python -m compileall -q app tests` passed;
  `python -m pip check` reported no broken requirements; `git diff --check`
  passed. Git showed no staged files. Secret ignore checks passed for `.env`,
  `.env.local`, `.venv`, and Streamlit secrets, and no secret-like files were
  found outside `.git` and `.venv`.

## 2026-12-19 — Full assignment Stage 1 planning

- Kept this turn to assumptions, stakeholder questions, and a proposed
  permission model. Existing Stage 2 schema and implementation were not
  changed.
- The new prompt leaves available hours, cloud/services, and student/free
  credits as placeholders. Earlier workspace context identifies Windows
  PowerShell 5.1; confirm if the development OS has changed.
- Added proposed (unconfirmed) assumptions and a reusable decision-record
  skeleton to `docs/decision-log.md`; no cloud provider, retention period,
  endpoint, pricing, or identity-provisioning policy was invented as settled.
- AI output to verify before implementation: official provider API endpoints,
  terms/rate limits; the pinned Streamlit version's `st.login` support; actual
  cloud free-tier/credit eligibility and 14-day costs; and the hiring contact's
  interpretation of adoption proxies and role boundaries. These were not
  independently verified during this planning-only stage.

## 2026-12-19 — Stage 3: Provider verification, schema review, collectors

- Applied Prajna's confirmed decisions: Managers own one team; Members see team
  aggregates plus only their own detailed items; first Google login is pending
  without scope until Admin assignment; collection is daily; raw JSON payloads
  expire after 30 days; seed data is synthetic. Hours and cloud/credits remain
  placeholders. Environment confirmed as Windows PowerShell 5.1.
- Verified GitHub's repository endpoint and rate-limit policy from the
  [official REST API rate-limit documentation](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api).
  One live unauthenticated repository GET returned HTTP 200 and rate headers
  limit=60, remaining=58. Documentation says 60/hour unauthenticated and
  generally 5,000/hour authenticated.
- Verified PyPI Stats endpoint and policy from
  [its API documentation](https://pypistats.org/api/): recent downloads
  endpoint, daily updates, 180-day series, and IP-based limiting without a
  documented fixed numeric window. One live package request returned HTTP 200
  and headers advertising limit=60, remaining=53 with a reset timestamp.
- Verified a live HN Algolia `/api/v1/search` query returned HTTP 200. Its
  response had no numeric rate-limit header; the
  [Algolia HN Search repository](https://github.com/algolia/hn-search) was
  archived by GitHub on 2026-02-10 and provides no numeric quota. The unrelated
  Firebase HN API's rate-limit statement was not applied to Algolia.
- Separately exercised the HN Algolia `numericFilters=created_at_i>=...` query
  used by the collector: HTTP 200, one hit returned, and the API reported 672
  matches for the broad test query. This verifies accepted filter syntax, not
  a guaranteed complete count or published quota.
- Added provider request clients using Python's standard library, optional
  GitHub token via `GITHUB_TOKEN`, input validation, explicit HTTP/JSON errors,
  and extraction of `Retry-After`/rate-reset metadata. No automatic retries
  were added; daily scheduling and failure handling remain for the later
  orchestration/deployment work.
- Updated the schema for OIDC subject, active/pending state, and zero scope for
  pending users. Updated member-detail queries to exclude team-shared and
  other-member item details. Added raw-payload expiration with a metadata
  tombstone to preserve metric foreign-key traceability; the expiration
  function exists but still needs a daily scheduler.
- Docker became available, so schema and seed scripts were run in a disposable
  PostgreSQL 17 container with an isolated Python runner. The first runner
  setup missed creating `/workspace`; this was corrected before the next run.
- The first PostgreSQL run found a test SQL splitter incorrectly splitting a
  semicolon inside a quoted JSON string; added quote-aware splitting and a
  focused regression test. The next run exposed PostgreSQL's reserved
  `current_user` identifier used as a query alias; changed it to `member_user`.
  The disposable containers were stopped and removed after each run.
- The first PostgreSQL run after the SQL-splitter fix passed 16 tests and
  failed the member-scope test because `current_user` is reserved by
  PostgreSQL. Renamed that alias in the test and example query.
- Final PostgreSQL-backed run: 18 passed against a disposable PostgreSQL 17
  database. This included schema/seed execution, pending-user scope, member
  visibility, raw storage idempotency, payload expiry with metric traceability,
  uniqueness, and cross-organization/team constraint checks. The test runner
  and database containers were stopped and removed.
- Final local Windows run without `TEST_DATABASE_URL`: 10 passed and 8
  PostgreSQL integration tests skipped. This is expected because the Windows
  host does not have PostgreSQL/libpq installed. `compileall` and `pip check`
  passed.
- AI output to double-check: PyPI's live limit header was a single observation
  and does not establish a stable time window; HN Algolia has no verified
  numeric quota and is archived; recheck provider limits before deployment.
  The 30-day policy expires raw JSON payloads while retaining metadata
  tombstones, not deleting every raw_data row.

## 2026-12-19 — GitHub publication workflow setup

- Confirmed the workspace is `C:\Users\Prajna Shetty\team-data-hub`, on
  `main`, with no local commits and no existing remote before setup.
- Confirmed `https://github.com/shettypp/Progress_assignment.git` is public,
  has no branches or commits, and reports `main` as its default branch.
- Added that repository as `origin`, renamed the empty local branch to `main`,
  and confirmed the remote still has no refs.
- Git author identity was present, but its configured email was personal.
  Prajna chose the GitHub ID-based no-reply email for this public repository.
  Applied `user.name` and `user.email` locally in `.git/config`; global Git
  identity was not changed.
- Verified Git Credential Manager 2.9.1 is configured as the credential
  helper and its command is available for browser sign-in if a push requires
  authentication.
- Scanned publication-bound files for private-key blocks, provider-token
  formats, credential assignments, and email addresses. No credential pattern
  was found; email matches are synthetic `example.test` fixtures. No
  environment files, secret files, database dumps, or temporary test files
  are candidates for publication.
- Added `AGENTS.md` with the requested future-stage review/test/scan/commit/
  push rules and expanded `.gitignore` for temporary test output, database
  artifacts, nested Streamlit secrets, and Python caches.
- A parallel `git check-ignore` call emitted one transient `.git/config`
  access warning while branch/remote configuration was running; rerunning the
  Git checks sequentially succeeded. No changes were lost.
- Created the database/raw-storage commit
  `13386cbf5a7a12841445cd50883c361802e9713b` and provider-collector commit
  `9d91d3f76268fbac86937c0bb7f80253fa47fef`, both authored with the approved
  no-reply address. They are local and not yet pushed while documentation and
  the future-workflow instructions are finalized.

## 2026-12-19 — Initial GitHub publication verified

- Created three non-backdated commits on `main` with the user-approved
  repository-local no-reply author identity:
  - `13386cbf5a7a12841445cd50883c361802e9713b` —
    `feat: establish PostgreSQL schema and raw storage`
  - `9d91d3f76268fbac86937c0bb7f80253fa47fef4` —
    `feat: add provider collectors and tests`
  - `8abbd4cf809916d3b8503755bbcad321fbe9ca54` —
    `docs: document project decisions and GitHub workflow`
- `git push -u origin main` succeeded without force. `git fetch origin`,
  `git rev-parse origin/main`, and `git ls-remote --heads origin` confirmed
  the remote `main` tip matched the local documentation commit above. The
  remote history contains those three commits in order.
- Git Credential Manager was configured and available; the push completed
  without requesting credentials in chat.
- This entry records the three commits and their verified push. A small
  follow-up documentation commit containing this record is being prepared.

## 2026-12-19 — Stage 4: Processing and collection

- Read `AGENTS.md`, the Stage 2 schema, all collector/storage code, current
  tests, and the architecture/decision/AI logs before implementation.
- Inspected public provider payloads and the PyPI API docs: GitHub repository
  JSON has `stargazers_count`, `forks_count`, `open_issues_count`, and
  `pushed_at`; PyPI's unfiltered `recent` response has the three requested
  rolling-window counts; Algolia story hits include `points` and
  `num_comments`, and `nbHits` may be non-exhaustive. No private API data or
  credentials were used.
- Added pure provider transformations with strict integer, null, negative,
  timestamp, object, and missing-field checks. Optional fields are explicitly
  limited to GitHub `pushed_at` and Algolia `nbHits`; null `nbHits` is omitted,
  not converted to zero. Empty HN hit lists produce valid zero-valued sample
  observations. GitHub open issues may include pull requests; HN sums are
  explicitly limited to retrieved hits.
- Added six-hour per-source collection runs, raw-before-processing persistence,
  source-atomic metric transactions, stable observation timestamps for
  same-slot retries, safe JSON log events, bounded retries, and executable
  collection/retention commands. No schema migration or dependency-manifest
  change was needed.
- The first disposable Linux PostgreSQL suite attempt ended with 56 passed and
  11 setup errors because the project's intentional Psycopg pure-Python
  dependency had no `libpq` in the runner. Corrected the test environment by
  installing `psycopg[binary]` only in the throwaway Linux runner; no binary
  dependency was added to the Windows project. The final PostgreSQL 17 run
  passed **82 tests**.
- Final Windows-host run passed **70 tests** and skipped **12 PostgreSQL
  integration tests** because `TEST_DATABASE_URL` was unset. Python
  compilation, `pip check`, and `git diff --check` all passed.
- Secret-pattern scan found no private keys, provider tokens, or cloud-key
  patterns. The sole email-pattern match was the existing fictional
  `invalid@example.test` test fixture. Ignore checks confirmed `.env`, `.venv`,
  and Python caches are excluded. Both disposable containers and their
  temporary Docker network were removed.
- Remaining verified weaknesses: PyPI refreshes once daily, so six-hour
  observations can repeat; Algolia retrieved-hit sums are not complete totals;
  a provider outage can leave old values as the latest observation. The
  scheduler, stale-data presentation, stale-run reconciliation, Google sign-in,
  authorization, UI, CI/CD, and AWS deployment are still deferred.
- AI output to double-check before later presentation work: choose a staleness
  threshold suitable for provider outages, avoid summing historical snapshots
  as though they were distinct events, and keep the distinction between
  ecosystem signals and actual employee AI adoption visible.

## 2026-12-20 — Stage 5: Google OIDC and tenant authorization

- Implemented the Stage 5 identity adapter, pending-account provisioning,
  database-resolved authorization, parameterized tenant-scoped reads/writes,
  Admin bootstrap, inactive-account migration, and minimal Streamlit sign-in
  and role-assignment interface. Updated the setup, architecture, and decision
  documentation. The full dashboard and deployment remain out of scope.
- Installed the declared dependencies on Windows after an initial transient
  PyPI DNS/timeout failure. Verified Streamlit 1.68.0, Authlib 1.9.12,
  `streamlit_app` import, `st.login`/`st.logout` availability, and a clean
  `pip check`. The Linux requirements install and dependency check also
  succeeded in the disposable runner.
- The first host test attempt exposed a test-helper `TypeError`: `email` was
  passed both positionally and as a claim override. Corrected the test to
  apply overrides to the claims dictionary. A later host run passed 79 tests
  and skipped 25 PostgreSQL-only tests; `compileall` passed.
- An initial PostgreSQL run had three test assertion failures because the
  assertions assumed only seed metrics and ignored the Stage 4 retry metric.
  Corrected those checks to assert tenant/source scope and compare retained
  counts rather than assuming fixture order.
- A subsequent PostgreSQL run reported 103 passed and one failed in
  `test_manager_reads_and_manages_only_its_team`. The test had deactivated
  Noah and then tried to assign a new source to him. The service correctly
  refused an inactive assignee; the test now reactivates Noah before creating
  the source. The targeted PostgreSQL test then passed (**1 passed**), and the
  final full PostgreSQL-backed suite passed (**104 passed**).
- During the finalization attempt, one runner dependency download timed out
  and one PowerShell Docker mount argument was initially constructed
  incorrectly; both attempts stopped before tests. The corrected runner
  reused the declared Linux dependencies, and the final targeted/full runs
  completed. Disposable containers and the Docker network were removed.
- Prajna reported that the overall Stage 5 execution had taken approximately
  19 hours. For this finalization pass, implementation was frozen; only the
  corrected test, this log, review, secret scan, and Git publication were
  performed.
- OAuth credentials and Google Console configuration were not supplied, so
  real Google browser sign-in remains unverified. The placeholder example is
  committed; the real secrets file remains absent and ignored. No cloud
  resources were created.
- AI output to double-check: confirm the Google OAuth client has the exact
  local/deployment callback URLs, verify the assessor test-user list while the
  consent screen is in Testing, and perform one real browser sign-in after
  configuration. Current tenant filtering is application-enforced, not
  PostgreSQL RLS.
## 2026-12-20 - Stage 6 dashboard

- Extended Streamlit with scoped metrics, history, freshness and management.
  Fixed a test mock that submitted a form unintentionally. Compilation and
  63 dashboard and processing tests passed with pytest caching disabled.
- Streamlit AppTest stalled during local socket setup in the sandbox.
  A separate member dashboard smoke test passed outside it with synthetic
  rows. Live PostgreSQL and Google sign-in were not exercised.

## 2026-12-20 - Stage 7 continuous integration

- Added push and pull request checks. Verified YAML parsing, trigger and service
  settings, URL consistency and Bash syntax using existing local tools.
- Compilation and pip check passed. Local pytest passed 84 tests and skipped
  25 PostgreSQL tests with the test URL unset. GitHub Actions, PostgreSQL,
  Gitleaks and pip-audit execution await the manual push.

## 2026-12-20 - Stage 8A preflight

- Read-only CLI inventory confirmed both instance offerings after connectivity
  retries. IAM and DNS inventories were restricted. Used public regional CSVs
  after Pricing API denial. Prepared local policy drafts only. No resources,
  deployments or policy attachments were made.

## Stage 8B preparation

- Verified user, subnet and image with read-only CLI and rendered ignored JSON.
  Windows denied the default pytest temp folder. A fresh ignored workspace
  temp folder resolved it. Six offline tests passed and 39 simulated requests
  matched local CLI model fields. No cloud writes or live DB tests.

## 2026-12-20 - Stage 8B failure investigation

- Inspected the script, runbook and ignored ledger. Its last record was a
  CreateDBSubnetGroup attempt around 10:45:58 UTC with no success record.
  The operator reported InvalidParameterValue. The wrapper captures stderr
  but retains only the code and gives generic MFA/IAM advice. This lost the
  service message. Future diagnostics should retain sanitized service text
  and a request ID when available without logging raw payloads or credentials.
- Corrected a local query assembly error and verified the source account
  against the ledger before accepting inventory. Both intended DB subnets
  were available with 251 free IPv4 addresses each and public auto-assignment
  off. RDS offered PostgreSQL 17.12 in both zones. Offline field, ID, name
  and local policy checks passed. They cannot prove the original wire values.
- Both CLI profiles received AccessDeniedException for CloudTrail event
  lookup. No local CLI history database was present. DescribeEvents rejected
  the db-subnet-group filter, so I queried all supported sources over the
  last hour and found no matching project event. That filter error was
  separate from the provisioning failure. No provisioning retry or AWS writes.

## 2026-12-20 - Stage 8B recovery implementation

- The owner supplied CloudTrail evidence of missing RDS service-linked
  credentials and reported manual creation of AWSServiceRoleForRDS with
  AmazonRDSServiceRolePolicy. Both profiles denied iam:GetRole. Fixed the
  wrapper that stripped AWS error detail and tested the reported message.
- Compilation and 26 targeted provisioning tests passed with mocked AWS calls.
  Tests cover the original interruption, read-only recovery, changed resources,
  late conflicts, original token reuse and a second interruption.
- Live --recover verification passed in ap-south-2. The account, profile,
  seven network records, ownership, routes and group rules matched. No
  downstream conflicts were found. The ledger hash stayed unchanged and
  no recovery journal was created. No live creation or deletion was attempted.

## 2026-12-20 - Recovery verification and Stage 8C planning

- Matched the owner's success report and recovery ledger to read-only AWS
  inventory in ap-south-2. Checked health, managed node connectivity, profile,
  encryption, group rules, subnet routes, tags and retention. No unexpected
  duplicates were found among the inspected resources. The regional inventory
  included one EC2 instance, one EBS volume, one RDS instance, one DB subnet
  group, three security groups, five subnets and two route tables.
- The project log group had seven-day retention and zero streams. Parameter
  Store metadata showed no project parameters. No secret values were read.
  No shell session, SQL connection, provisioning or app deployment was run.
- Drafted the Stage 8C plan. The local provisioning, dashboard and processing
  suites passed 89 tests. GitHub main matched the parent of the local recovery
  commit before publication.

## 2026-12-20 - Stage 8C server preparation attempt

- Verified DNS, EC2 identity and SSM Online/connected. A PowerShell quoting
  error prevented the first read-only host probe. Retried with an ignored
  JSON file. The base profile received AccessDeniedException on SendCommand.
  Stopped the stalled provisioning-profile probe. That role's reviewed
  policy has no SendCommand grant. No IAM or network changes were made.
- Prepared a guarded Amazon Linux 2023 SSM script. The wrapper and embedded
  Bash syntax checks passed. The ignored local copy matches the recovery
  instance ID. SSM showed no invocations at verification time. Installation
  and host-side validation remain pending an authorized Console run.
  OAuth registration is owner-reported. No credentials were read.

## 2026-12-20 - Stage 8C deployment handoff

- Host setup and Git installation were operator-confirmed. GitHub API access
  failed in the sandbox. The bounded external read confirmed CI success for
  b24a90b before these additions. The new release checks its own run.
- The Windows Streamlit help command hit a console encoding error. UTF-8
  output let me verify the flags. The first local suite passed 103 tests
  and failed one. The mocked process replacement returned into the job path.
  Added an explicit return and reran successfully with 104 tests across
  deployment, provisioning, dashboard, processing and collectors.
- Python compilation, Bash syntax (host script and nine runbook blocks),
  four simulated CI outcomes and static unit and SQL checks passed. No live
  psql, systemd, SSM execution, Google sign-in, HTTPS or CloudWatch writes
  were tested. The operator must verify these in sequence on the host.

### Stage 8C continuation

- Operator reports installation, three providers and zero users after init.
  Read-only checks found the expected runtime profile, running host, online
  SSM and only the database SecureString. IAM policy and group listing was
  denied. Runtime policy templates are not proof of effective access.
  DescribeDocument returned InvalidDocument for team-data-hub-deploy.
- Added interactive finish and resume. Compilation, Bash syntax and 110
  targeted tests passed. Corrected the mock service state and Windows input
  line endings in the local harness. Eight simulated flows passed including
  resume, pause and failure gates. No live service or IAM changes. OAuth
  parameter creation, login, jobs and public verification remain pending.

### Stage 8C check failure at fd695de

- Traced finish through OAuth validation, DNS and check. Confirmed the
  wrapper discarded the distinction between parameter, URL and database
  failures. The operator reports both SecureStrings exist.
- Added sanitized validation labels and a diagnostic mode. Compilation
  and 30 deployment tests passed, including malformed port redaction,
  database checks and suppression of log writes. No remote execution.
  Await the fixed diagnostic label before proposing a production fix.

### Stage 8C DB_CONNECT investigation

- Recorded the operator-reported transition from URL_HOST to DB_CONNECT
  after endpoint correction. Added a separate read-only probe with bounded
  connection attempts, sanitized driver classification and no raw output.
- Compilation, Bash syntax checks and 46 offline deployment and probe tests
  passed. Simulations covered DNS, TCP, certificate and login failures,
  password encoding, SQLSTATE handling and success. No live probe, password
  reset or infrastructure changes were performed.

### Stage 8C production and Stage 8D automation
- Operator verified the public DuckDNS dashboard, Google sign-in, pending
  denial, Admin and Manager assignment, GitHub, PyPI and Hacker News sources,
  three sources collected with zero failures and nine metrics, successful
  retention, both timers active and enabled, and a populated dashboard.
- Correcting the RDS endpoint resolved URL_HOST. DB_CONNECT followed.
  The operator reports password encoding and authentication problems resolved.
  Subsequent collection confirms working access. The exact credential repair
  and SQLSTATE were not supplied. No password reset is inferred.
- Public HTTPS health returned ok. Verified instance tag and online agent.
  IAM lookups denied, provider creation timed out with unknown outcome and
  SSM CreateDocument was denied. Administrator setup must check existing state.
- Parsed YAML and Bash after retrying with access to the isolated validator.
  54 offline tests passed including simulated failure rollback. Await actual
  GitHub deployment and receipt before claiming delivery.

### Stage 8D CloudShell blocker

- Operator reported an account verification error in CloudShell. Converted
  the pinned setup into Console instructions and prepared local copy-ready
  JSON and YAML. No AWS edits, CloudShell deletion or support wait.
- Verified the rendered policies against the pinned templates, parsed JSON
  and compared document bytes. Activation and live CD evidence remain pending.
