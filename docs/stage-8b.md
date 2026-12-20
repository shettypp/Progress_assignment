# Stage 8B | Administrator runbook

Preparation only. Stop after the read-only checks. No deployment or AWS
write is authorized by this document. This supersedes the IAM setup sequence
in [Stage 8A](stage-8a/PLAN.md). Use a trusted administrator session with MFA.
Never generate root keys, share credentials or attach AdministratorAccess.

## Console setup

From the project root in Windows PowerShell, run the following if local
copies are missing. This uses the existing team-data-hub IAM user for STS
and EC2 reads. Check the target account in Console against target.json.
The folder is ignored by Git. Never upload or stage it.

```powershell
.\.venv\Scripts\python.exe scripts\provision.py --render
Get-ChildItem .\secrets\stage-8b
```

Use the seven rendered JSON policies under secrets/stage-8b. Do not paste
the templates or target.json. For any inline policy, open the specified
role or user, Permissions > Add permissions > Create inline policy > JSON,
replace all text, review validation findings, Next, enter the policy name
and Create policy. Stop on errors. Keep the default path / and check for
existing roles, extra grants, SCPs and boundaries before proceeding.

1. IAM > Users > team-data-hub-deployer > Security credentials > Assign
   MFA device. If needed enroll an Authenticator app, scan privately,
   enter two consecutive codes and finish. Record that device ARN locally.
   Root MFA is separate. CLI AssumeRole needs a code-producing device.
2. IAM > Roles > Create role > AWS service > EC2 > EC2. Next, skip
   managed policies, Next, name team-data-hub-runtime, Create role.
   Check the Trust relationships tab against runtime-trust.json. The
   EC2 use case creates a same-name instance profile. Check its ARN on
   the summary. If missing, stop and reconcile the role/profile. Do not
   use the custom trust wizard for this EC2 role.
3. Add runtime.json as TeamDataHubRuntime on that role.
4. IAM > Roles > Create role > Custom trust policy. Replace all text with
   provision-trust.json. Next, skip managed policies, Next, name
   team-data-hub-provision and Create role. In the role summary choose
   Edit and set maximum session duration to one hour. The account principal
   ending in :root delegates to this account. ArnEquals restricts it to the
   verified IAM user and Bool requires MFA. This also makes removing the
   user's assume permission meaningful. Check for other STS grants.
5. On that role add provision-network.json as TeamDataHubNetwork and
   provision-services.json as TeamDataHubServices. These are separate
   inline policies. Check that the pinned image and public subnet match
   target.json. The future web group is scoped by VPC, Name and Project.
6. IAM > Roles > search AWSServiceRoleForRDS. Only if absent, add
   rds-first-use.json as TeamDataHubRdsFirstUse on the provisioning role.
   Remove this optional grant after RDS creates its service-linked role.
7. On the IAM user add assume-provision.json as TeamDataHubAssumeProvision.
   Leave the operator and GitHub policies unattached. No deployment role,
   GitHub trust or SSM command document is needed for preparation.

## Temporary CLI access

Keep the existing source profile and its credentials unchanged. Open
%USERPROFILE%\.aws\config locally. Append this separate role profile once,
substituting the account from target.json and the exact IAM user MFA device
ARN. Do not add access keys to this file. Do not use a self-referencing
source_profile. The role ARN is also the Resource in assume-provision.json.

```ini
[profile team-data-hub-provision]
source_profile = team-data-hub
role_arn = arn:aws:iam::ACCOUNT_ID:role/team-data-hub-provision
mfa_serial = EXACT_USER_MFA_DEVICE_ARN
role_session_name = team-data-hub-console-operator
duration_seconds = 3600
region = ap-south-2
output = json
```

Run in an interactive terminal. Enter MFA only at the local CLI prompt.
The CLI obtains and caches short-lived STS credentials in the user profile.
Protect the cache. Never export or paste session keys. Use the source
profile for routine reads.

```powershell
aws sts get-caller-identity --profile team-data-hub-provision --region ap-south-2 --query Arn
.\.venv\Scripts\python.exe scripts\provision.py
```

Expect assumed-role/team-data-hub-provision/ in the ARN. Default mode
only reads. It checks the account, profile, pinned image, VPC DNS, routes,
subnet overlap, offerings and name/tag conflicts. It cannot test write
access, actual capacity or all quotas. Stop here for Stage 8B.

## IAM review of the nine original files

| File | Decision |
| --- | --- |
| runtime-trust | EC2 service principal only. |
| runtime | Single-name parameter reads on three paths. Removed batch reads and document metadata access. Use a current SSM Agent, local log agent config, host-* streams and no metrics. No access to the master secret. |
| provision-trust | Exact user ARN plus MFA, with the account principal requiring user-side authorization. |
| assume-provision | Single role, MFA required. Remove after setup. |
| provision-network | Replaced unused status/AZ reads with preflight reads. Exact instance profile and DB identifiers. Project-tag creation, association and group changes. |
| provision-services | Pinned AMI, subnet, profile, tagged web group, encrypted disks, IMDSv2, private encrypted DB and managed master password. Removed Parameter Store writes. Added log tagging. |
| operator | MFA for starting sessions and document access check. Reserve for temporary user access with MFA-backed session credentials and actual instance ID. Treat as privileged. |
| github-trust | Future only. Verify exact immutable or legacy main subject, account provider and audience. No wildcard. |
| github-deploy | Future only. Requires the actual instance ID, project tag and fixed reviewed document. Invocation status has regional visibility. |

Use a separate administrator for later Standard SecureString creation,
including the app DB URL, Streamlit auth TOML and optional collector token.
RDS owns a separate master secret. This adds roughly $0.20 over 15 days
at $0.40 per month plus requests. Confirm the regional rate. No password
is passed to the script. The master secret prefix is generated by RDS.
Create/tag permissions require RDS as the last calling service. KMS key
metadata access covers regional keys since the AWS-managed key ID is unknown.
No KMS decrypt, grants or secret reads are granted to the provisioner.
Global IAM calls are restricted by ARN. Remaining wildcards cover inventory,
generated IDs, log streams, SSM channels and command status as described in
Stage 8A. IAM cannot enforce one launch, exact firewall ports or safe user
data. Treat the provisioning role as privileged and keep access temporary.
After removing user authorization, revoke active provisioning sessions in
IAM or wait for expiration. Do not remove shared account roles.

## No-cost hostname

Claim a unique unused label at [Duck DNS](https://www.duckdns.org/) using
your own account. Use a random non-identifying label. Keep control through
teardown and protect the provider token. Before launch, test saving the exact
URI below in Google Auth Platform > Clients > Web application. Use External
Testing and explicitly add test accounts. No wildcard, IP, port or trailing
slash. If required, verify control of the assigned hostname via Search
Console DNS TXT. Check Google accepts that specific hostname before spending.
A shared provider may be blocked or rate limited. If rejected, pause and
obtain another authorized delegated hostname. Do not bypass domain checks.

```text
https://YOUR-LABEL.duckdns.org/oauth2callback
```

After approval and launch, point the Duck DNS A record at the public IPv4,
clear unrelated AAAA records, confirm resolution, then run Caddy with
YOUR-LABEL.duckdns.org as the site and reverse_proxy 127.0.0.1:8501.
Keep 80 and 443 open for public ACME and redirects. Check the trusted chain,
WebSockets and exact Streamlit redirect_uri before signing in. Update DNS
on address changes. Remove OAuth callbacks and DNS before releasing the IP.

## Recovery after the first RDS subnet group request

Keep the original resources.jsonl and target.json in secrets/stage-8b.
Use one trusted checkout. Refresh the MFA role session interactively if
needed. This command only verifies the ledger against live AWS inventory.

```powershell
.\.venv\Scripts\python.exe scripts\provision.py --recover
```

Only after explicit approval to create billable resources, use this command
instead of the original launch. It repeats verification and uses the original
EC2 client token. No existing network resource is recreated or edited.

```powershell
.\.venv\Scripts\python.exe scripts\provision.py --recover --confirm RECOVER-team-data-hub-ap-south-2
```

This path accepts only a ledger ending at the first create-db-subnet-group
request. It checks for downstream conflicts at preflight and again before
each creation. It creates resources.recovery.jsonl exclusively in the same
ignored directory before writes. Any prior recovery attempt, unexpected
resource or mismatch requires manual reconciliation. Preserve both files
and inspect AWS after any failure. Never clear a guard to force a retry.
The local file guard does not coordinate launches from separate checkouts.

## Future launch and teardown

Only after separate authorization, review cost, confirm an administrator can
clean up, and start a fresh MFA session. Run from the repository root once.
The following command incurs charges. Do not run it as a test.

```powershell
.\.venv\Scripts\python.exe scripts\provision.py --apply --confirm CREATE-team-data-hub-ap-south-2
```

The EC2 permission probe needs actual security groups and therefore occurs
inside apply after network creation. RDS has no equivalent probe. This
creates infrastructure only. It does not configure DNS, application software,
timers, log forwarding, credentials, schema or CI/CD. Verify encryption,
routes, security groups, SSM registration, backups and costs in Console.
On a fresh production database later use psql with TLS verify-full and
ON_ERROR_STOP to run sql/initialize_production.sql from a trusted operator
session. It loads 001, only three provider definitions and 003 atomically.
Never load 002_seed.sql in production. Use a restricted application login
and follow the existing pending Google user bootstrap after first login.

Failure or interruption can leave chargeable resources. Inspect the ignored
secrets/stage-8b/resources.jsonl ledger and Console immediately. A request
may have succeeded even without a recorded response. Never blindly retry,
delete the ledger or use tag-only bulk deletion. Use a separate authorized
administrator. Match account, region, ledger IDs, creation time and tags.

1. Disable application jobs and releases. Remove OAuth callback and DNS.
   Preserve approved data and decide on final snapshot retention first.
2. Terminate only the recorded EC2 instance. Verify its root disk and
   public IP were released. Stopping alone leaves storage charges.
3. Delete the exact project RDS instance. Wait for deletion. Review retained
   automated backups, final snapshots and managed secret status. Delete
   retained data only with approval. Retained snapshots can incur fees.
4. Delete the project DB subnet group. Remove the two groups' cross-references
   before deleting them. Disassociate the two private subnets from the
   project route table and remove only those subnets and that table.
   Preserve the default VPC, public subnets, main route and internet gateway.
5. Review log retention and later application parameters. Remove only project
   resources approved for disposal. Remove temporary grants and unused
   dedicated roles/profile. Preserve shared AWSServiceRoleForRDS and OIDC.
   Check billing and remaining disks, snapshots, IPs and logs the next day.

References include [EC2 profiles](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_use_switch-role-ec2_instance-profiles.html),
[CLI roles](https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-role.html),
[RDS credentials](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/rds-secrets-manager.html),
[service-linked role](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/UsingWithRDS.IAM.ServiceLinkedRoles.html),
[Secrets Manager pricing](https://aws.amazon.com/secrets-manager/pricing/),
[Google policies](https://developers.google.com/identity/protocols/oauth2/policies),
[Duck DNS TXT](https://www.duckdns.org/spec.jsp) and
[Caddy HTTPS](https://caddyserver.com/docs/automatic-https).
