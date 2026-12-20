# Evaluation | 20 December 2026

## Release evidence

[CI #10, attempt 2](https://github.com/shettypp/Progress_assignment/actions/runs/50652428349) passed PostgreSQL 17 integration, isolation, compilation, dependency checks, Gitleaks and pip-audit. [CD #3](https://github.com/shettypp/Progress_assignment/actions/runs/50655073044) executed the deploy job from 17:12:23 to 17:12:47 UTC (24 seconds, 31 seconds total reported by the operator). The commit matches across GitHub and the independent CloudWatch read.

- SHA `92065e62fe63d0d4085f6523475243364c7f2cff`
- SSM command `6081c339-4ddf-45fc-8db2-d32361a1794d` returned Success.
- CloudWatch group `/team-data-hub/app`, stream `host-deploy`, receipt `506550730441:92065e62fe63d0d4085f6523475243364c7f2cff:success`. The prefix combines run ID and attempt.
- Independent public GET of [Streamlit health](https://team-data-hub-prajna.duckdns.org/_stcore/health) returned HTTP 200, body `ok`, TLS verification code 0. This checks reachability, not an authenticated session.

Local Windows Python 3.12.10 passed compilation and pip check. Unscoped discovery hit denied access to an ignored validator folder. Running `python -m pytest tests -q` against the project suite produced **164 passed, 25 skipped** in 3.15 seconds without a local test database. The CI database step passed separately. No production data was used for pytest.

## Cases

Live operator observations, cloud reads and test fixtures are distinguished below. Test names refer to [the suite](../tests/).

| # | Exercise | Expected | Actual and evidence |
|---|---|---|---|
| 1 | Sign in with Google | Return through HTTPS callback | Operator signed in successfully. |
| 2 | First login without approval | No protected data | Operator saw pending restriction. Dashboard test also recorded no protected reads. |
| 3 | Assign Admin and Manager | Scope each account by role | Operator confirmed both assignments and a populated dashboard. Separate CI coverage checks team scope. |
| 4 | Register three independent providers | One active source per provider | Operator added GitHub, PyPI and Hacker News. |
| 5 | Collect the three sources | Three successful results with three metrics each | host-collect at 16:05:58 UTC recorded 3 sources, 0 failures, 9 metrics. |
| 6 | Run retention | Complete even with nothing due | host-retention at 16:06:01 UTC succeeded with 0 expired. The expiry fixture separately preserved references. |
| 7 | Supply two HN stories with 1,000 reported matches | Sum only retrieved stories | Processing test returned 2 stories, 14 points, 6 comments. |
| 8 | Simulate invalid provider JSON and timeout | Reject malformed input and classify timeout | Both collector tests passed. |
| 9 | Retry the same source and slot | No overwrite or duplicate | CI metric retry test preserved the existing observation. |
| 10 | Fail processing on one source | Preserve raw response and continue | PostgreSQL pipeline test passed, including isolation of failed processing. |
| 11 | Attempt cross-organisation membership or source assignment | Reject mismatched keys | Both database constraint tests passed in CI. |
| 12 | Read Member data and attempt writes | Own detail and team aggregate only | PostgreSQL scope and denial tests passed. No live Member sign-in verified. |
| 13 | Present old observations | Warn after 12 hours | Mock dashboard displayed three warnings and three history charts for older fixtures. |
| 14 | Fail release health | Restore previous SHA and timers | Simulated Bash rollout restored the previous checkout and restarted timers. No live outage induced. |
| 15 | Deliver a successful main push | Executed job, matching receipt and health | CD #3 passed all three checks above. |

## Failures and weaknesses observed

| Case | Expected | Actual | Explanation and response |
|---|---|---|---|
| 16. RDS provisioning | Create subnet group | Failed with InvalidParameterValue | The wrapper suppressed the reason. CloudTrail identified missing service-linked credentials. Manual role setup and guarded recovery reused the network. |
| 17. First database check | Validated application connection | Generic ValueError, then URL_HOST | Incorrect RDS hostname and a catch-all message concealed the failed check. Fixed endpoint and added safe labels. |
| 18. Corrected endpoint | Login succeeds | DB_CONNECT persisted | Password encoding and authentication trouble was reported resolved. Exact SQLSTATE and repair are unknown. The probe now separates network, TLS and login stages. Collection later succeeded. |
| 19. First automation attempts | Deploy after green CI | CD #1 and #2 skipped | A green CI alone could not establish delivery. CloudShell verification blocked setup. Console activation and CI rerun produced the matching CD #3 receipt. |
| 20. Freshness vs meaning | A new poll should expose meaningful change | Six-hour slots can repeat daily PyPI counts | Rolling windows overlap. Compare like windows and never add snapshots to estimate unique usage. |
| 21. Recovery resilience | Dashboard survives host loss | Design inspection found one EC2 and Single-AZ RDS | No redundant serving path. Restore and load tests remain outstanding. |

**Unverified:** assessor access, live Member behaviour, automatic timer firing and 3,000-user capacity. Active timers and successful operator-triggered jobs alone cannot establish scheduled execution.
