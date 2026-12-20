# Stage 8D automated releases

After approval, use an administrator CloudShell session in ap-south-2.
From a clean checkout of the reviewed commit run
`bash deploy/setup-cd.sh ACCOUNT_NUMBER`. The script checks the account,
reuses a matching OIDC provider, creates or checks version 1 of the fixed
Command document and creates a new role. It stops on a pre-existing role.
Never attach the policy to an unknown trust. No host IAM change is needed.

Set the printed AWS_DEPLOY_ROLE_ARN as a GitHub repository Actions variable.
After activation, rerun the successful **CI** push on current main if needed.
Watch CD and require the deploy job to run and report the exact revision.
Confirm the matching SSM command succeeded, the public HTTPS health response
is ok and the signed-in dashboard still works. A skipped job is not evidence.
Protect main and workflow edits. The app can access its runtime secrets.

CD uses a short OIDC session after a successful main push CI run. GitHub
can send only the named document to the tagged instance and read only the
host-deploy stream. The agent accepts a revision and numeric run identifier,
checks main and CI independently, locks the host, pauses timers and refuses
active jobs. Database, dependency and unit changes require separate review.
No provisioning, migrations, password operations or certificate replacement.
Health checks cover the database, log delivery, Streamlit, local HTTPS and
timers. Public reachability and Google sign-in require separate verification.

## Rollback

On failed preflight after checkout or failed health, the document restores
the prior SHA and restarts the web service. Check the Previous and Restoring
lines in SSM Run Command history and confirm both timers resumed. A receipt
timeout alone leaves deployment state unknown. Inspect history before retrying.
To reverse a healthy but unwanted release, revert the offending commit via
a reviewed GitHub revert on main. The revert must pass CI.

If the host was interrupted, remove the role variable to pause new releases,
wait for SSM and jobs to finish and use browser Session Manager. Use only
the previous known-good full SHA from that command's history.

```bash
sudo bash -euc '
cd /opt/team-data-hub/app
exec 9>/run/team-data-hub-deploy.lock
flock -n 9
[[ $1 =~ ^[0-9a-f]{40}$ && -z $(git status --porcelain) ]]
git checkout --detach "$1"
systemctl reset-failed tdh-web
systemctl restart tdh-web
systemctl start tdh-collect.timer tdh-retention.timer
curl -fsS --retry 12 --retry-connrefused --retry-delay 2 --max-time 5 http://127.0.0.1:8501/_stcore/health
' rollback PREVIOUS_SHA
```

Verify public HTTPS before restoring the role variable.
