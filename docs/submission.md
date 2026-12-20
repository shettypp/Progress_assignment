# Submission pack | Team Data Hub

## Camera script | 4 minutes 50 seconds

Record one continuous video with your face visible and clear audio. Set a timer. Preload two browser profiles with different approved accounts, the public repository, GitHub Actions and AWS Console. Crop account IDs and email addresses. Keep password managers, notifications, tokens, parameter values and private logs off screen. Do not change production data. Allow time to scroll and point during each segment.

| Time | Exact screen and action | Narration |
|---|---|---|
| 0:00-0:25 | Live DuckDNS URL. Show signed-out **Sign in with Google**, then switch to the authenticated Admin tab. | "I built Team Data Hub so an engineering lead can compare repository activity, package downloads and public discussion without opening three tools. Google establishes identity. The database decides what each person can see. A new identity waits for approval." |
| 0:25-1:05 | Admin **Global overview**. Show role and scope, GitHub latest values, **Historical observations** selector and last successful collection. Scroll to PyPI and Hacker News. | "This is the deployed Admin view. I can see all teams. Here is the observation time and the last successful collection. I can switch historical series. A single point is a snapshot, so I would wait for more observations before calling it a trend. PyPI windows overlap and discussion totals cover the retrieved stories. None of these proves an employee used AI." |
| 1:05-1:40 | Admin **Team totals** then **Account and source management**. Avoid showing personal data. Switch to Manager profile and point out **Team overview**. | "Team totals use the latest observation for each source. An Admin approves roles globally. Here I have switched to a different Google account. This Manager has one team. The application reloads role and scope from PostgreSQL and binds them into queries. Hiding controls alone would not protect another team's data." |
| 1:40-2:15 | Manager **Account and source management**. Show **Provider**, leave the identifier blank and click **Track source**. Show **Enter a source identifier.** | "Here is a failure case. I submitted an empty source. The form rejected it before inserting a row. A valid source can be assigned to an active Member. A Member gets their assigned details and team aggregates. I tested that boundary in the database suite. I am demonstrating Admin and Manager live." |
| 2:15-2:55 | GitHub > sql > 001_schema.sql. Find processed_metrics, its unique constraint and raw reference. Switch to sql/example_queries.sql and show a join. | "A source belongs to a team and a provider. Each collection attempt has a run. A raw JSON response is stored separately from normalized metrics. This reference lets me trace a value. The unique source, metric and observation time protects a six-hour slot from duplicate retries. After 30 days we clear payloads while preserving lineage. Here is the join across organisations, teams and users." |
| 2:55-3:35 | AWS Hyderabad > EC2 > Instances, then RDS > Databases > team-data-hub > Connectivity & security and Configuration. Show state, private access, PostgreSQL and encryption. | "Caddy terminates HTTPS on one EC2 instance. Streamlit listens on loopback. PostgreSQL runs on private encrypted RDS. This keeps operations manageable for one developer. The trade-off is one web host and a Single-AZ database. Three thousand means registered users. I assumed ten concurrent sessions and would measure before scaling." |
| 3:35-4:05 | CloudWatch > Log groups > /team-data-hub/app > host-collect, then host-retention. Show numeric receipts only. | "The collection completed with three sources, zero failures and nine metrics written. Retention also succeeded. Timers are enabled. These receipts prove the jobs ran. To prove scheduling I would correlate the next timer firing with a fresh completion. The dashboard warns after twelve hours so a stale value is visible." |
| 4:05-4:40 | GitHub Actions > CI #10 attempt 2 and CD #3 > deploy. CloudWatch > host-deploy. Match the receipt SHA. | "The pipeline checks dependencies, secrets and PostgreSQL tenant isolation. The successful main run triggered this deployment. GitHub used short-lived OIDC credentials. The restricted document checks the revision and health, and can restore the previous checkout. This receipt matches the deployed commit. The deploy job took 24 seconds." |
| 4:40-4:50 | Return to the dashboard, camera visible. | "My next priorities are a restore drill and a realistic concurrency test. I would ask teams what decision they want these metrics to support." |

## Final checklist

- [x] Public repository, setup, [schema](../sql/001_schema.sql), [synthetic fixtures](../sql/002_seed.sql), [join examples](../sql/example_queries.sql), [tests](../tests), [evaluation](evaluation.md), [decisions](decision-log.md), [AI reflection](ai-working-log.md) and [safety, cost and operations](operations.md).
- [x] [CI](https://github.com/shettypp/Progress_assignment/actions/runs/50652428349), [executed CD](https://github.com/shettypp/Progress_assignment/actions/runs/50655073044), SSM success and HTTPS health verified on 92065e6. Confirm the newest release after the documentation push.
- [ ] Billing > Budgets. Confirm an active budget and a working email alert. If missing, create a monthly cost budget with actual and forecast notifications. CLI visibility was denied.
- [ ] Obtain designated assessor Google addresses privately. While OAuth is in testing add each under Google Auth Platform > Audience > Test users. Have them sign in, then verify each pending identity. Approve only the agreed scope. Admin is global and requires explicit authorisation. Never send passwords. Test from a separate browser and keep sign-in available for at least 14 days after submission.
- [ ] Exercise a real Member account with an assigned source. Verify own detail, team totals and no management UI. Check the next timer firing using the [operations steps](operations.md). These and assessor access remain unverified until observed.
- [ ] Record the video, check audio, camera and duration under 5:00, upload and test playback as an external viewer. Review the AI reflection for accuracy. Be prepared to explain the code, run a join and make a small change.
- [ ] Check the invitation for the actual recipient and deadline. Replace the video placeholder below, test all links, send and retain confirmation. Set a calendar reminder for the end of the 14-day review window. Part B awaits shortlisting.

## Email draft

**Subject** Team Data Hub submission | AI Engineering Intern 2026 | Prajna

Hello Progress hiring team,

Please find my Team Data Hub submission below. The application combines GitHub, PyPI Stats and Hacker News data in a role-scoped dashboard.

- Live application https://team-data-hub-prajna.duckdns.org
- Public repository and README https://github.com/shettypp/Progress_assignment
- Video [INSERT VIEWABLE VIDEO LINK]
- Evaluation https://github.com/shettypp/Progress_assignment/blob/main/docs/evaluation.md
- Design decisions https://github.com/shettypp/Progress_assignment/blob/main/docs/decision-log.md
- AI working log https://github.com/shettypp/Progress_assignment/blob/main/docs/ai-working-log.pdf
- Safety, monitoring and cost https://github.com/shettypp/Progress_assignment/blob/main/docs/operations.md

Please use **Sign in with Google** with your designated review account. First login creates a pending account. If we have not arranged access, please send the Google email addresses and roles you need so I can enable the test audience and approve each account after sign-in. No password sharing is needed. I will keep the application available for at least 14 days after submission.

Thank you for your time.

Prajna
