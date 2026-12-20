# Operations, safety and cost

## Capacity and cost model

Plan for 3,000 registered identities across fewer than 10 organisations and 100 teams, 300 daily active users and 10 concurrent Streamlit sessions. Assume 20 enabled shared sources, one per provider query, four collection slots per day, three metrics per source. This produces 80 normal fetches/day, 87,600 metric rows/year and roughly 2,400 live raw payloads at 30 days before retries. Raw metadata and metrics continue growing. Users read shared results, so provider traffic scales with sources. This is an assumption, not a benchmark.

Hyderabad, USD, 730 hours. Using the [Stage 8A recorded regional rates](stage-8a/PLAN.md#budget-for-360-hours), excluding taxes and credits. This estimate assumes the current small deployment and no paid domain, NAT gateway, load balancer or standby.

| Component | Calculation | USD/month |
|---|---|---:|
| EC2 t3.small | 730 x 0.0224 | 16.35 |
| Single-AZ RDS PostgreSQL db.t4g.micro | 730 x 0.021 | 15.33 |
| One [public IPv4](https://aws.amazon.com/vpc/pricing/) | 730 x 0.005 | 3.65 |
| Encrypted EBS | 16 GB x 0.0912 | 1.46 |
| Encrypted RDS storage | 20 GB x 0.131 | 2.62 |
| Baseline | Before usage-dependent charges | **39.41** |
| Planning reserve | Logs, transfer, backups, burst credits, secrets | 10.00 |
| Total | Approximately USD 22.74 over 14 days at the same rate | **49.41** |

Three separate HTTPS requests from the development workstation on 20 December returned HTTP 200 in 2.723, 0.666 and 0.495 seconds (median 0.666). This includes network and TLS, excludes sign-in and SQL, and cannot establish capacity. Measure p95 dashboard latency at 10 then 30 concurrent sessions with synthetic tenants. Inspect SQL plans and bound historical reads before increasing compute. Watch connection counts, CPU credits and memory pressure. If sustained contention remains, resize the bottleneck first. Avoid cache keys shared across authorisation scopes.

## Safety

- Google OIDC identifies the user. Verify issuer, subject, email verification and token times. No domain-based grants. Pending and inactive users cannot read protected data. Admin handles global approvals, Managers operate one team and Members receive only assigned detail and aggregate context. Recheck database roles on each operation. A small team aggregate may still reveal an individual contribution.
- Treat source identifiers, API responses and identity claims as untrusted. Use fixed provider endpoints, encoded parameters, bounded HN search, 15-second request timeouts, JSON structure and nonnegative count checks. Preserve raw JSON separately. Use bound SQL and composite tenant keys. Never execute provider text. Isolation is in application code, so SQL credentials bypass its filters.
- Use an unprivileged service user and separate application database role, encrypted volumes, private RDS, verified hostname and regional CA. Caddy terminates HTTPS. Keep Streamlit on loopback and administrative access in SSM. Keep SecureStrings out of Git, shell arguments, recordings and logs. Rotate compromised values, restart web and verify authentication. Jobs retrieve secrets at startup.
- Protect main, review workflow changes and keep OIDC scoped to this repository and branch. [CD](stage-8d.md) permits one document and instance and one receipt stream. A compromised release could still use runtime access. CI scans history and dependencies. Never suppress a failed scan.

## One-person runbook

**Daily during assessment.** Check public health and login, latest observation times, and CloudWatch Logs > /team-data-hub/app. host-check confirms preflight, host-web records startup, host-collect and host-retention report numeric outcomes, host-deploy records release receipts. Seven-day log retention is shorter than the review window. Preserve sanitized evidence before expiry. Check AWS Budgets for an enabled cost alert and confirmed recipient. Review actual spend daily and keep the app live for at least 14 days after submission.

**Verify schedules.** In browser Session Manager run the following read-only checks. Collection is due at 00, 06, 12 and 18 UTC and retention at 02:15 UTC. Compare LAST and NEXT with matching service completion and a new cloud event after a due time without invoking a manual job.

```bash
sudo systemctl list-timers 'tdh-*' --all
sudo journalctl -u tdh-job@collect.service -u tdh-job@retention.service --since yesterday --no-pager
```

**Diagnose in order.**

| Symptom | Check and action |
|---|---|
| Site unavailable | Compare DuckDNS A record with EC2 public address after stop/start. Check EC2 status, Caddy, certificate and loopback health. Never bypass TLS. |
| Sign-in loop or access denied | Verify exact /oauth2callback URL, Google test audience and account status. Confirm role and team privately, then sign out and back in. |
| Missing or stale data | Check active sources, assignment and team, latest successful job and 12-hour warnings. Inspect provider errors and rate limits. After recovery retry once in the same slot if needed. |
| Database error | Check private connectivity, RDS status, certificate path and the sanitized [probe](../deploy/probe.py). Confirm URL encoding without printing secrets. Never reseed. |
| Failed release | Compare CI SHA, OIDC subject, SSM command status and receipt. Follow [rollback](stage-8d.md#rollback). A timeout alone is inconclusive. |

**Weekly.** Review access, scan findings, OS and Python updates, free storage, connections, credits and RDS backup status. Review a dependency update in isolation and test before rollout. RDS backup retention is configured for one day. For an incident, pause writes, identify a recovery point, restore separately after cost approval, verify counts and tenant constraints, and switch the endpoint only after checks. No restore drill or high availability is claimed. Revoke temporary access after assessment. Review only project-tagged resources before any approved teardown.
