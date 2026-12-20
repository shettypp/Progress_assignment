# Stage 8C application deployment plan

Planning only. The owner completed infrastructure recovery. Preserve both
local ledgers. Do not repeat provisioning. The steps below require separate
deployment approval.

1. **Access and release.** Confirm an authorized operator can start an SSM
   session and a database administrator can access the RDS-managed credential.
   Keep SSH closed. Transfer a CI-passing commit without Git credentials or
   local secrets. Use a dedicated unprivileged Linux user and a Python 3.12
   virtual environment. Install requirements.txt and run pip check.
2. **Database.** From EC2 verify PostgreSQL connectivity on 5432 with the
   actual RDS DNS endpoint, AWS CA bundle and sslmode=verify-full. Confirm
   team_data_hub is fresh. As schema owner run psql -X -v ON_ERROR_STOP=1
   -f sql/initialize_production.sql. Check for three provider rows and zero
   users. Never run 002_seed.sql. Create the real organization and team.
   Grant a separate non-owner login only required schema usage and table
   access. Keep owner credentials out of application services.
3. **Hostname and identity.** Reserve a controlled DuckDNS label, point its A
   record at the current EC2 public IPv4 and check public resolution. Keep the
   DuckDNS token off the host for manual updates. Recheck the address after
   stop/start. Register https://YOUR-LABEL.duckdns.org/oauth2callback exactly
   in the Google Web client and Streamlit. Confirm Google accepts the hostname
   and authorize test users if the consent screen is in Testing.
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
