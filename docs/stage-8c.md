# Stage 8C application deployment plan

The operator reports host preparation complete. Continue with the
[first-release runbook](stage-8c-release.md). The preparation notes below
are historical. Do not repeat provisioning or host setup.

## Server preparation only

The DuckDNS A record matched the EC2 public address. Systems Manager
reported the approved Amazon Linux 2023 node online and connected.
The owner confirmed Google client creation, callback registration and
test-user setup. No OAuth configuration or database work belongs here.

Use the existing authorized SSM Console session in ap-south-2. The project
CLI user can inspect connectivity but received AccessDeniedException on
SendCommand. A connected agent alone does not authorize commands.

1. Compare the instance ID to the run-instances result in the ignored
   recovery ledger. In [Systems Manager Run Command](https://docs.aws.amazon.com/systems-manager/latest/userguide/running-commands-console.html)
   choose Run command, AWS-RunShellScript and manual instance selection.
   Target only the verified host. Do not target all tagged nodes.
2. Paste the full local secrets/stage-8b/prepare-host.sh into Commands.
   That ignored copy is rendered for this host. To recreate it, copy
   [the template](../scripts/prepare-host.sh) locally, replace
   EXPECTED_INSTANCE_ID with the verified instance ID and use LF line endings.
   Leave optional output destinations and notifications disabled. No credentials
   or environment values are needed.
3. Run once. Check the invocation status and stdout. Require Success, Python
   3.12 in /opt/team-data-hub/.venv, a successful pip check, the PostgreSQL
   client version, the non-root team-data-hub identity and the final
   "Stage 8C host checks passed" marker. On failure inspect the failing check
   before retrying. Never remove unexpected directories to force a retry.

The script checks the instance ID with IMDSv2 and leaves system Python
unchanged. It creates a non-login account with home /var/lib/team-data-hub.
The root-owned /opt/team-data-hub contains app and .venv owned by the service
user. The PostgreSQL package is client-only. The pip check covers the base
environment. Application dependencies and code come in the release step.

## Later application deployment

The following steps require separate approval. Preserve both recovery ledgers.
Do not repeat infrastructure provisioning.

1. **Access and release.** Confirm an authorized operator can start an SSM
   session and a database administrator can access the RDS-managed credential.
   Keep SSH closed. Transfer a CI-passing commit without Git credentials or
   local secrets. Use the prepared service account and Python 3.12
   virtual environment. Install requirements.txt and run pip check.
2. **Database.** From EC2 verify PostgreSQL connectivity on 5432 with the
   actual RDS DNS endpoint, AWS CA bundle and sslmode=verify-full. Confirm
   team_data_hub is fresh. As schema owner run psql -X -v ON_ERROR_STOP=1
   -f sql/initialize_production.sql. Check for three provider rows and zero
   users. Never run 002_seed.sql. Create the real organization and team.
   Grant a separate non-owner login only required schema usage and table
   access. Keep owner credentials out of application services.
3. **Hostname and identity.** Recheck the existing DuckDNS A record against
   the current EC2 address. Keep the
   DuckDNS token off the host for manual updates. Recheck the address after
   stop/start. Match Streamlit to the registered Google client
   callback https://YOUR-LABEL.duckdns.org/oauth2callback and confirm
   the test-user list before sign-in.
4. **Configuration.** An administrator stores Standard SecureStrings under
   /team-data-hub/ named database-url and streamlit-auth, with github-token
   optional for collection. Use a postgresql+psycopg URL with verified TLS.
   Follow .streamlit/secrets.example.toml for the auth block, with a strong
   cookie secret. Use the instance role to fetch individual parameters at
   startup. Pass DATABASE_URL privately to each required process. Materialize
   secrets.toml only for Streamlit in a mode-0600 runtime file on tmpfs.
   Keep credentials out of process arguments, unit files, Git and logs.
5. **Service and TLS.** Configure a systemd service with the release working
   directory, dedicated user, restart on failure and the virtual environment's
   streamlit run streamlit_app.py --server.address=127.0.0.1 --server.port=8501
   --server.headless=true. Check /_stcore/health locally. Use Caddy on 80/443
   with the confirmed hostname and reverse_proxy 127.0.0.1:8501. Verify the
   public certificate, HTTP redirect, WebSockets and Google callback before
   sharing. No public Streamlit or database port is required.
6. **Access and jobs.** Verify the intended Google identity appears as pending.
   Use the operator-only app.auth.bootstrap command from the README once.
   Test pending denial and team isolation before enabling real tracked sources.
   Run the virtual environment's python -m app.collect and python -m app.retention
   manually once. After success, enable persistent systemd timers for collection
   at 00:00, 06:00, 12:00 and 18:00 UTC and retention at 02:15 UTC daily.
   Verify next runs, exit status and dashboard freshness. Forward sanitized
   application logs to /team-data-hub/app using host-* streams. Exclude OAuth
   query strings, tokens and raw responses.

If checks fail, pause timers, stop the affected service and retain the database
and infrastructure for diagnosis. Revert to a known-good release if available.

References include [RDS TLS](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/PostgreSQL.Concepts.General.SSL.html),
[Streamlit authentication](https://docs.streamlit.io/develop/concepts/connections/authentication)
and [Caddy automatic HTTPS](https://caddyserver.com/docs/automatic-https).
