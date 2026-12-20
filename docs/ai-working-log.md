# AI working log and reflection | Prajna

**Team Data Hub · 19–20 December 2026 · Codex**
I used AI during development, debugging, testing and documentation. The dashboard uses deterministic calculations. No model scores employees or makes access decisions.

## Three useful instructions and results

1. **Access control.** I asked Codex to reuse the database authorisation functions and keep a first login pending. It wired the role views to scoped queries and added negative tests. I checked Google sign-in, pending denial and Admin and Manager access live. Member coverage is automated.
2. **Database diagnosis.** I asked it to separate DNS, TCP, certificate and login failures without exposing credentials. The probe reported fixed categories. Correcting the endpoint exposed a second connection problem. Later collection verified working access.
3. **Delivery.** I asked for deployment only after successful main CI, without permanent AWS keys or an unrestricted shell. Codex produced a fixed SSM command and rollback tests. I activated OIDC in the Console. CD #3 ran and the CloudWatch receipt matched the commit.

## Two AI mistakes I caught

- The generated provisioning wrapper hid the AWS error behind InvalidParameterValue. I compared it with CloudTrail, which identified missing RDS service-linked credentials. I created the service role. The revised wrapper retained safe diagnostic detail and recovery reused the network.
- An AI-written Manager test disabled a Member and then tried to assign a source to that inactive account. The PostgreSQL failure exposed the contradictory setup. The test reactivated the Member before assignment. The access rule stayed intact.

## Learning

The new technology I explored was AWS Systems Manager's custom Command document. I started with browser Session Manager, then traced how GitHub OIDC authorises a fixed deployment. When CloudShell was blocked, I configured the integration in the Console and learned to distinguish a skipped workflow from a real rollout by checking the deploy job and its receipt.

## Questions for stakeholders before version 2

1. Which decision should a change in downloads trigger, and what direct usage evidence would justify calling it adoption?
2. How small can a team be before aggregate metrics reveal an individual's activity?
3. Which outage duration and data loss window are acceptable, and what budget supports them?

## One more week

First I would verify assessor and Member sessions and observe unattended jobs. Then I would test concurrent sessions with synthetic tenants, measure slow queries and rehearse a restore. I would use those results to prioritise alerting and capacity changes.

[Detailed development history](https://github.com/shettypp/Progress_assignment/blob/92065e62fe63d0d4085f6523475243364c7f2cff/docs/ai-working-log.md) · [Evidence](evaluation.md)
