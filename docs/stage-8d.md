# Stage 8D automated releases

## Console activation without CloudShell

Use the existing administrator in the deployment account. Select Hyderabad
(ap-south-2) for Systems Manager. Leave November resources and the EC2 role
unchanged. Source revision `15247f61fcf6040ea384cc61fdbf824e745aee92`.

1. IAM > Identity providers. Open token.actions.githubusercontent.com if
   present and confirm sts.amazonaws.com is an audience. Reuse it unchanged.
   If the audience is missing, stop for review. Only if absent, choose Add
   provider > OpenID Connect, URL https://token.actions.githubusercontent.com,
   audience sts.amazonaws.com, then Add provider.
2. Systems Manager > Documents > Owned by me. Check team-data-hub-deploy.
   If present, verify version 1 exactly matches the [pinned YAML](https://github.com/shettypp/Progress_assignment/blob/15247f61fcf6040ea384cc61fdbf824e745aee92/deploy/document.yml).
   Stop on a mismatch. If absent, Create document > Command or Session,
   name team-data-hub-deploy, type Command, editor YAML. Replace all example
   content with the pinned file. Create and verify Active, version 1.
   Keep it private. Do not run it manually.
3. IAM > Roles. Stop if team-data-hub-github exists until its trust and
   permissions are reviewed. Otherwise Create role > Custom trust policy.
   Paste the rendered trust JSON, skip managed policies, name the role
   team-data-hub-github and create it. Open the role > Permissions > Add
   permissions > Create inline policy > JSON. Paste the rendered permissions
   JSON, choose Next, name it Release and create it.
4. [Repository Actions variables](https://github.com/shettypp/Progress_assignment/settings/variables/actions)
   > New repository variable. Set AWS_DEPLOY_ROLE_ARN to the ARN copied from
   the role overview. Verify any existing value before changing it.
5. [CI runs](https://github.com/shettypp/Progress_assignment/actions/workflows/ci.yml)
   > latest push for the current main SHA > Re-run all jobs. Wait for CI
   success, then check [CD](https://github.com/shettypp/Progress_assignment/actions/workflows/cd.yml).
   Require a green deploy job with Verified and the same SHA. Match its
   command ID to Success under Systems Manager > Run Command > Command
   history. Confirm the host-deploy receipt in /team-data-hub/app, HTTPS
   /_stcore/health returning ok and populated metrics after sign-in.
   A skipped job or a healthy previous release does not establish CD success.

For the rendered JSON use the local console handoff or substitute the
account ID in both [trust](stage-8a/github-trust.json) and
[permissions](stage-8a/github-deploy.json) templates, owner ID 153827006,
repository ID 1502984011 and instance ID i-014f2cbe2ea30c723. Keep the
immutable subject and all conditions intact.

## Deployment checks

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
