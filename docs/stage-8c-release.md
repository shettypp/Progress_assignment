# Stage 8C | First release via browser Session Manager

Use only the existing Amazon Linux host in Hyderabad. No SSH, infrastructure
creation, IAM edits, long-lived AWS keys or additional log groups. The owner
reports host preparation, Git, DNS and OAuth registration complete. These are
operator steps, not proof of an installed release. Run one block at a time
in an interactive Bash session on the verified host. Stop on any failed
command. Do not enable shell tracing, print parameters or share terminal logs.

## 1. Check CI, install the release and dependencies

Paste this entire block. It rejects a failed, pending or missing main push
run, checks the cloned SHA against that run and refuses a nonempty app
directory. Only the empty code directory changes to root ownership. The
virtual environment stays owned by the unprivileged application user.

```bash
sudo bash -eu -o pipefail <<'RELEASE'
base=/opt/team-data-hub
repo=shettypp/Progress_assignment
url=https://github.com/$repo.git
command -v aws git python3.12 curl psql openssl
sha=$(timeout 30 git ls-remote --exit-code "$url" refs/heads/main | cut -f1)
[[ $sha =~ ^[0-9a-f]{40}$ ]]
curl -fsS --max-time 20 "https://api.github.com/repos/$repo/actions/workflows/ci.yml/runs?event=push&branch=main&head_sha=$sha&per_page=1" |
python3.12 -c 'import json,sys
runs=json.load(sys.stdin)["workflow_runs"]
if not runs or runs[0]["head_sha"] != sys.argv[1] or runs[0]["conclusion"] != "success":
    sys.exit("Stop: no successful CI push for this revision")
print("CI passed:", sys.argv[1])' "$sha"
cd "$base"
[[ -d app && ! -L app && -z $(ls -A app) ]] || { echo 'Stop: inspect app directory'; exit 1; }
chown root:team-data-hub app
chmod 0750 app
umask 022
timeout 90 git clone --depth 1 --single-branch --branch main "$url" app
[[ $(git -C app rev-parse HEAD) == "$sha" ]] || { echo 'Stop: main changed'; exit 1; }
chmod 0750 app
bash app/deploy/host.sh install
RELEASE
```

Record the printed SHA. Expect pip check to report no broken requirements,
a Streamlit version and a CA subject. If CI is pending check
[Actions](https://github.com/shettypp/Progress_assignment/actions/workflows/ci.yml).
If cloning already succeeded, verify the installed SHA against the green
push with `sudo git -C /opt/team-data-hub/app rev-parse HEAD`. After
resolving an installation error retry only `tdh install` using the function
below. Do not overwrite an existing release or continue after a SHA mismatch.

## 2. Initialize the fresh database once

Define this function again in each new SSM terminal. Replace the example
site with the existing hostname, without a scheme or trailing slash.

```bash
tdh() { sudo bash /opt/team-data-hub/app/deploy/host.sh "$@"; }
SITE=YOUR-LABEL.duckdns.org
getent ahostsv4 "$SITE"
```

Match the address to EC2. In RDS > Databases > team-data-hub copy the
**endpoint hostname only**. Confirm this is the new empty database.
Use the master credentials link under Configuration to retrieve the
RDS-managed password through the administrator Console. Prepare a separate
random 40-character alphanumeric app password in a password manager so
it is URL-safe. Use a private, trusted terminal with no keystroke recording.
Never paste either password at a shell prompt.

```bash
tdh init
```

Enter the endpoint, then the owner password at the hidden psql prompt.
Enter the real organization and team names. At the two hidden tdh_app
password prompts enter the **app** password. Expect 3 providers and 0 users.
The script requires verify-full with the regional CA and checks TLS. It
uses sql/initialize_production.sql, never 002_seed.sql. The owner creates
the schema. The application gets read access and required inserts and
column updates only. The existing initializer commits before the login
and team transaction. On interruption inspect the database as owner
before continuing. Do not retry initialization against populated tables.

## 3. Secure configuration

In Systems Manager > Parameter Store in ap-south-2 use Create parameter
for each exact name. Choose Standard, SecureString and the default aws/ssm
key. If a name exists stop and review. Never paste these values into the
terminal or Git. Replace placeholders in the Console value field only.

**/team-data-hub/database-url** (one line, app login only)

```text
postgresql+psycopg://tdh_app:APP_PASSWORD@RDS_ENDPOINT:5432/team_data_hub?sslmode=verify-full&sslrootcert=/opt/team-data-hub/rds.pem
```

**/team-data-hub/streamlit-auth** (one multiline TOML value). Use the
registered production callback and existing Google Web client. Generate
a fresh stable cookie secret of at least 32 random bytes encoded as hex.

```toml
[auth]
redirect_uri = "https://YOUR-LABEL.duckdns.org/oauth2callback"
cookie_secret = "REPLACE_WITH_RANDOM_HEX"
client_id = "REPLACE_WITH_GOOGLE_CLIENT_ID"
client_secret = "REPLACE_WITH_GOOGLE_CLIENT_SECRET"
server_metadata_url = "https://accounts.google.com/.well-known/openid-configuration"
```

No master credential belongs in Parameter Store or on disk. The instance
role fetches parameters by name. The web process gets a private runtime
TOML in /run/tdh-web and services receive the URL in memory. Public GitHub
collection works without a token. If needed later, store a read-only token
in /team-data-hub/github-token and set USE_GITHUB_TOKEN=yes only in the
tdh-job@collect.service environment using a systemd drop-in.

```bash
tdh check
```

Expect a passed event. This tests the actual application SQL login, TLS,
provider count, absence of schema CREATE and writing to the existing
/team-data-hub/app CloudWatch group. Never weaken TLS or expand IAM on
failure. Check the endpoint, parameter names, key, role and network first.

## 4. Start Streamlit and HTTPS

Confirm only this deployment will use ports 80, 443 and 8501. The script
checks the [Caddy release](https://github.com/caddyserver/caddy/releases/tag/v2.11.9)
archive digest, validates the Caddyfile and verifies units before enabling.
Caddy runs with a dynamic user and persistent certificate storage. The web
service runs as team-data-hub on loopback. No inbound 8501 rule is needed.

```bash
tdh web "$SITE"
sudo systemctl is-active tdh-web tdh-caddy
curl -I --max-time 10 "http://$SITE/"
curl -fsS --max-time 15 "https://$SITE/_stcore/health"
```

Expect two active services, HTTPS redirect and ok. Allow a minute for
certificate issuance. If public loopback fails, repeat the HTTP checks
from your workstation. Never use curl -k. Verify the browser certificate,
WebSocket connection and Google sign-in. The first account should be pending.
For rotated secrets restart tdh-web. Jobs fetch parameters each run.

## 5. Promote the intended administrator

```bash
tdh pending
```

Enter the endpoint and owner password at the prompts. Privately match
the pending email to the intended verified Google account. Copy its UUID
only. Do not select by row order. The existing bootstrap checks the pending
state and absence of an active admin under an advisory lock.

```bash
tdh admin VERIFIED_PENDING_UUID
```

Expect succeeded. Sign out and back in. Check Admin controls, approve the
intended Manager against the real team, and add at least one valid public
tracked source as that Manager. Test pending denial and member isolation.

## 6. Test jobs, then schedule

```bash
tdh jobs
```

Require successful collection and retention, a positive source_count,
no failures and visible metrics. In CloudWatch Logs > /team-data-hub/app
inspect host-check, host-web, host-collect and host-retention. The CLI sends
startup events and numeric summaries directly, without raw child output,
credentials, HTTP queries or a separate agent. The web starting event alone
does not verify OAuth. Keep existing seven-day retention.

```bash
tdh timers
```

Check both NEXT entries. Persistent systemd timers run collection at 00,
06, 12 and 18 UTC, and retention at 02:15 UTC. Check the next scheduled
result and dashboard freshness. A failed job returns nonzero. Inspect
`sudo systemctl status tdh-job@collect.service --no-pager` locally.

## Stop safely

On failure stop affected installed units only. Disable timers with
`sudo systemctl disable --now tdh-collect.timer tdh-retention.timer`.
Stop any running jobs separately. For web rollback run
`sudo systemctl disable --now tdh-caddy.service tdh-web.service`.
Preserve the database, parameters, certificate state and both ledgers.
Do not repeat provisioning, grant broader permissions or load demo users.

References: [RDS TLS](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/PostgreSQL.Concepts.General.SSL.html),
[psql password prompts](https://www.postgresql.org/docs/17/app-psql.html),
[Streamlit auth](https://docs.streamlit.io/develop/concepts/connections/authentication).

## Resume after database initialization

For an existing installation at bbf0be6 with the database already initialized,
skip sections 1 and 2. Create only the missing SecureString in section 3.
Verify the **push** run on main succeeded for the exact 40-character release
SHA. Use the following in browser Session Manager with that SHA and your
registered hostname. This update assumes unchanged dependencies. Run it
interactively so the session stays connected to the prompts.

```bash
sudo bash -euc '
cd /opt/team-data-hub/app
sha=$1
[[ $sha =~ ^[0-9a-f]{40}$ && -z $(git status --porcelain) ]]
timeout 60 git fetch --no-tags https://github.com/shettypp/Progress_assignment.git "$sha"
git merge --ff-only "$sha"
[[ $(git rev-parse HEAD) == "$sha" ]]
exec bash deploy/host.sh finish "$2"
' finish VERIFIED_SHA YOUR-LABEL.duckdns.org
```

The command requires a clean checkout and a fast-forward. It validates the
OAuth settings, database and log delivery, starts the web services and tests
the redirect and certificate through loopback. Verify public HTTPS and Google
sign-in in a separate browser tab. Only after seeing pending approval, enter
your own verified Google email twice at the hidden prompts. No Google or RDS
password is requested. The existing bootstrap handles promotion. An already
active Admin can resume with the same email.

Sign out and in. A second Google test user must sign in before you can
approve them as Manager for the intended team. Have that Manager configure
a public source. Enter RUN to test jobs and enable timers after recent metrics
exist. Enter alone pauses safely. Run the same command to resume. Check
CloudWatch and dashboard freshness as in section 6. If the session closes
during a job, inspect systemd status before retrying. A partially enabled
timer pair requires inspection. A running web service keeps its current
configuration until restarted.

Use the existing session for this release. A future unattended deployment
would need a reviewed, fixed-function SSM document and separate GitHub
OIDC role approval. Keep identity bootstrap outside that document.
