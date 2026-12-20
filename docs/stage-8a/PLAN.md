# Stage 8A deployment plan

Historical design. For the revised policies and setup use [Stage 8B](../stage-8b.md).

Planning only. No AWS changes, policy validation calls or deployment jobs.
These JSON templates are for later administrator review. Do not upload them
with unresolved placeholders. Keep filled copies outside the repository.

## Read-only findings

The team-data-hub CLI profile authenticated as an IAM user. The sole VPC in
ap-south-2 was the default 172.31.0.0/16 with DNS hostnames and resolution on.
Its main table has the local route and an active internet gateway default
route. All three default subnets auto-assign public IPv4 addresses.

| Zone | Existing public range | Proposed use |
| --- | --- | --- |
| ap-south-2a | 172.31.0.0/20 | Web instance |
| ap-south-2b | 172.31.32.0/20 | Leave unchanged |
| ap-south-2c | 172.31.16.0/20 | Leave unchanged |

All three zones offered t3.small and PostgreSQL 17.7 through 17.12 on
db.t4g.micro with encrypted gp3 available from 20 GiB. Recheck availability
before launch. EC2 returned Amazon-owned AL2023 x86_64 image
ami-013f91d7f79da8fd1, available, root /dev/xvda. Re-resolve the public
parameter /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64
and verify owner amazon before filling AMI_ID.

Only the default security group existed, with self-referencing inbound access.
No instances, Elastic IPs, RDS DB instances, DB subnet groups or log groups
with prefix /team-data-hub were returned. IAM role and OIDC provider lists,
Route 53 zones and Pricing GetProducts were denied. The public AWS regional
CSV files supplied prices. Certificate, parameter, managed node, quota and
credit inventories remain unverified.

## IAM setup for a later approved stage

1. An administrator verifies the caller ARN, MFA device, GitHub provider and
   AWSServiceRoleForRDS. If absent, the administrator creates the RDS
   service-linked role for rds.amazonaws.com. Use IAM paths / throughout.
   No IAM creation rights are delegated. Confirm no broader policies on
   these roles and check organizational restrictions and permission boundaries.
2. Substitute ACCOUNT_ID with the 12-digit AWS account, PROVISIONER_USER
   with the exact user path and name after user/, VPC_ID with the default VPC
   ID, PUBLIC_SUBNET_ID with the existing 2a subnet ID and AMI_ID as above.
   Retain all ARN prefixes. Use the IAM policy editor to validate each
   completed policy and resolve errors before use. These drafts are JSON
   checked only. They target direct CLI operations, not CloudFormation.
3. In IAM Roles, create team-data-hub-runtime with runtime-trust.json as
   custom trust. Add runtime.json as an inline permissions policy. Create
   an EC2 instance profile with the same name and add that role via the IAM
   API or CLI. Do not add AmazonSSMManagedInstanceCore on top, since its
   parameter reads are broader than this application's needs.
4. Create team-data-hub-provision with provision-trust.json as trust and
   provision-network.json as inline permissions. Set the maximum session to
   one hour. Grant the named MFA user only assume-provision.json in addition
   to its existing baseline. Use an MFA-backed AssumeRole session for this
   stage. Do not replace the user's profile credentials. Tag each new
   network resource Project=team-data-hub on creation, with a dedicated web
   and database group. Do not tag shared resources. Check for conflicting
   project tags first. Record the new web group as WEB_SG_ID.
5. Substitute WEB_SG_ID, then add provision-services.json to the provisioning
   role. Pass the runtime profile only. Explicitly set the flags and sizes
   below. Supply Project=team-data-hub at creation for instance, volume,
   network-interface, RDS subnet group and DB instance. Record INSTANCE_ID.
   Remove assume-provision and end the provisioning session after setup.
   Provisioning is privileged because instance launch permits user data and
   security group rules can change exposure. IAM does not limit instance
   count to one or constrain every port. Review launch inputs independently.
6. If interactive maintenance is needed, the administrator enables Session
   Manager preferences with the account's SSM-SessionManagerRunShell
   document and grants operator.json to a designated MFA-protected IAM user
   only during maintenance. Replace INSTANCE_ID, leave the AWS username
   variable intact. Use CLI StartSession with this document and exact ID.
   Treat this access as root-equivalent. No SSH key or port 22.
7. An administrator creates the account-owned SSM Command document
   team-data-hub-deploy in ap-south-2 in the implementation stage. Accept
   only a commit SHA with allowedPattern ^[0-9a-f]{40}$ via ENV_VAR.
   Call a fixed root-owned helper. Fetch only shettypp/Progress_assignment,
   verify the SHA is the approved main revision, build as a restricted
   service user, swap releases atomically, restart, check /_stcore/health,
   and roll back and return nonzero on failure. Do not accept shell text,
   a repository URL or a branch parameter. Keep secrets out of command
   output. Public repo access needs no key. For a private repo arrange a
   read-only, repository-scoped fetch credential before enabling releases.
8. In IAM Identity providers, reuse or add OpenID Connect provider
   https://token.actions.githubusercontent.com with audience sts.amazonaws.com.
   Verify the repo's exact GitHub OIDC subject format. Replace OWNER_ID and
   REPO_ID with numeric IDs from GitHub repository metadata (owner.id and id).
   If the repository uses legacy branch subjects, replace the whole sub with
   repo:shettypp/Progress_assignment:ref:refs/heads/main instead. Never use
   a wildcard. Check case. An environment changes the subject and needs a
   separate trust review. Create team-data-hub-github with github-trust.json
   and github-deploy.json after substituting INSTANCE_ID. No AWS access keys.
   Protect main and workflow edits. A future job must require needs: checks,
   push to refs/heads/main only, contents: read and id-token: write at job
   scope. Use a 15-minute session, send only the fixed document and SHA to
   the single instance, and poll to terminal success. Fail on timeout.
   OIDC branch trust does not enforce CI success by itself.
9. Before any launch, agree a day-15 cleanup owner with separate deletion
   privileges. Remove the DNS record, terminate the instance, remove DB,
   backups and snapshots per retention approval, then remove project
   subnets, associations, table, groups, parameters, log group, document and
   roles. Preserve shared VPC, gateway and shared identity provider. Check
   billing afterward. These launch grants deliberately omit teardown.

### Permission boundaries

Regional actions require ap-south-2. IAM is global. PassRole targets only
the runtime role and EC2. Describe calls use * for regional inventory
where listing is needed. Generated EC2 IDs use type wildcards with project
tags or create-action conditions. The log stream prefix permits rotation.
SSM agent channel operations require wildcard resources. The registration
heartbeat uses regional scope before node registration. GetCommandInvocation
has no resource-level filter and can read other known invocation results in
this region. Never return sensitive output. GitHub cannot start a session,
edit the document or directly read parameters, but deployed code runs with
application privileges. Treat protected main as a production trust boundary.

## Proposed build order after approval

- Reuse the existing public subnet in 2a for one Linux t3.small with
  standard CPU credits, 16 GiB encrypted gp3 root, delete on termination,
  IMDSv2 required, hop limit 1 and no key pair. Use one auto-assigned public
  IPv4. It may change on stop/start, requiring a DNS update. No NAT gateway,
  load balancer, bastion or new public subnet.
- Create 172.31.48.0/24 in 2a and 172.31.49.0/24 in 2b after rechecking
  overlap. Disable public address assignment and explicitly associate both
  with a new local-only route table before creating DB subnet group
  team-data-hub. Never change the shared main route table.
- Web group accepts public TCP 80 and 443 only. Limit egress to HTTPS
  for SSM, GitHub, package sources, providers and AWS APIs plus TCP 5432
  to the DB group. Use VPC DNS and Amazon Time Sync. DB group accepts
  TCP 5432 only from the web group. Remove default unrestricted egress
  on both new groups. Keep 8501 bound to loopback.
- Create team-data-hub PostgreSQL 17.12 db.t4g.micro, Single-AZ in 2a,
  20 GiB encrypted gp3 with default service key, no autoscaling or public
  access, default parameter and option groups and one day of backups.
  Keep the master password operator-only in an approved secret store.
  Require TLS with sslmode=verify-full and the RDS CA bundle. Use a separate
  non-owner database login with only required table privileges.
- For a clean database use psql with ON_ERROR_STOP, run 001_schema.sql,
  insert only the providers block from 002_seed.sql, then apply
  003_inactive_users.sql. Prepare real organisation/team records separately.
  The complete seed creates a synthetic active admin that blocks the real
  first-admin bootstrap. Never load it into this database. After first
  Google sign-in verify the pending identity and run app.auth.bootstrap
  with the verified pending ID and --confirm using the operator procedure.
- Store Standard SecureStrings under /team-data-hub/ named database-url,
  streamlit-auth (the full auth TOML), and optionally github-token.
  Use aws/ssm and explicit Overwrite=false. The provisioning policy cannot
  rotate existing secrets. Use a separate administrator for rotation.
  Never place secrets in user data, shell history, GitHub or command output.
  Fetch specific names with decryption at service start. Supply DATABASE_URL
  and optional collector-only GITHUB_TOKEN privately. Materialize the native
  Streamlit secrets.toml only in a restricted runtime directory on tmpfs,
  mode 0600, exposed at the service user's .streamlit/secrets.toml.
- Use Python 3.12 in a venv with requirements.txt and pip check. Linux
  selects psycopg[binary]. Keep system Python intact. Run Streamlit as a
  non-root systemd service. Enable a current SSM Agent and confirm both
  interactive and fixed-document access. Set persistent systemd timers
  for python -m app.collect at 00, 06, 12 and 18 UTC and python -m
  app.retention at 02:15 UTC. Alert the operator on nonzero status.
- Forward sanitized service logs via a local CloudWatch agent file config
  to /team-data-hub/app, streams host-*, seven-day retention set by the
  provisioner. Disable custom metrics and avoid request queries, OAuth
  codes, claims, raw provider responses and credentials in logs.
- Point an existing controlled DNS A record at the instance. Use Caddy
  automatic public ACME certificates and renewals, HTTP redirect, and
  WebSocket reverse proxy to 127.0.0.1:8501. Keep XSRF protections enabled.
  Register exactly https://HOST/oauth2callback as the Google Web client
  callback and Streamlit redirect_uri. Configure External consent and test
  users where required. Verify DNS, HTTPS chain, WebSockets, sign-in,
  pending access and each role before sharing. Avoid stale AAAA records.

## Budget for 360 hours

USD on-demand, before credits and taxes. Storage uses 360/730 of a month.
EC2 0.0224/hour = 8.06, RDS 0.021/hour = 7.56, IPv4 0.005/hour = 1.80,
EBS 16 x 0.0912/month prorated = 0.72, DB 20 x 0.131/month prorated = 1.29.
Total from unrounded figures = 19.44. Reserve 5 for low-volume logs,
transfer, backups and burst credits. With an illustrative 18% tax on
24.44 this is about 28.84. No domain purchase, paid DNS, cross-AZ traffic,
extra IOPS, advanced parameters or retained resources assumed. Neither
credit pool is deducted. Budget alerts are advisory. Stop and review if
spend approaches 30. This is a single point of failure, suitable for a demo.

[EC2 prices](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonEC2/current/ap-south-2/index.csv)
and [RDS prices](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonRDS/current/ap-south-2/index.csv)
are public regional offers. See [public IPv4 pricing](https://aws.amazon.com/vpc/pricing/),
[GitHub OIDC](https://docs.github.com/en/actions/reference/security/oidc),
[RDS networking](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_VPC.WorkingWithRDSInstanceinaVPC.html),
[RDS TLS](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/PostgreSQL.Concepts.General.SSL.html),
[Streamlit authentication](https://docs.streamlit.io/develop/concepts/connections/authentication)
and [Caddy HTTPS](https://caddyserver.com/docs/automatic-https).
