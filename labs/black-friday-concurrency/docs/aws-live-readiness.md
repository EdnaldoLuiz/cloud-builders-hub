# Integration and live validation gate (6.3.4c)

Status: static integration review and corrections passed offline tests on 2026-12-12; local prerequisite check passed on 2026-12-13; maintainer live authorization pending. No account access, IAM mutation, Terraform cloud plan or provisioning performed.

Changes: wire deploy/destroy/recover to the CLI, but require exact AWS_LAB_LIVE_CONFIRM=account:us-east-1:lab for all live CLI entry points (Lab Manager, fixture and managed matrix). This is an operator acknowledgment, not IAM authorization, a budget enforcement mechanism, or proof the checklist passed. Do not set it before explicit live approval. All earlier per-operation confirmations and plan checks remain. Cleanup uses both binary plan SHA-256 and manifest SHA-256, which binds the reviewed object keys and records; the key list is displayed privately. Allow only expected computed EC2 stop drift (state/public IPv4/public DNS, same ID, stopped with no public IP/DNS) in the destroy plan, while refusing structural drift. Use default Terraform workspace explicitly; reject ambient CLI overrides as before. Verify exact remote readiness marker and distinct STS principal IDs for CLI matrix execution; different named profiles alone are insufficient. No IAM permissions granted by this gate.

## Local prerequisite check

From lab root, run:
```bash
bash scripts/aws-lab.sh doctor
```
Only executable version checks, no account configuration or AWS API calls. Python >=3.10, AWS CLI v2, Terraform >=1.9,<2, Java 25, Session Manager plugin, Git, ss and Bash. For missing tools use official installers: [AWS CLI](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html), [Session Manager Ubuntu](https://docs.aws.amazon.com/systems-manager/latest/userguide/install-plugin-debian-and-ubuntu.html), [signature verification](https://docs.aws.amazon.com/systems-manager/latest/userguide/install-plugin-linux-verify-signature.html). No upgrades needed for already compatible versions. The tool check is not an account authorization and does not validate actual provider schemas or session behavior. Maven wrapper uses the reviewed checkout; ensure JAVA_HOME matches Java 25.

## Identity and permission gate

Before enabling live commands, identify the existing non-root account access method (IAM Identity Center/temporary assumed role preferred; do not create access keys here). Configure named operator and separate app principal locally. No credentials, full account number, config/credentials files, SSO URLs/tokens or Terraform state should be pasted into chat or committed. Exact 12-digit account confirmation is entered locally. Administrator review [candidate permissions](aws-operator-iam.md) and restrict resource scope. IAM CreateRole/PutRolePolicy plus PassRole can permit privilege escalation even with a fixed role name; an external administrator must constrain effective role permissions, e.g. an enforced permissions boundary or tightly controlled provisioning role. No blanket grant or unverified policy claimed. The actual account access model is unknown. Local app policy is created by Terraform, not automatically attached; before the managed matrix, an authorized administrator attaches it to the distinct temporary application identity, verifies effective permissions, and detaches/revokes sessions before destruction. Do not change existing account IAM without approval.

## Cost review (2026-12-12; us-east-1; USD)

Four hours for two t4g.small at planning rate $0.0168/h = $0.1344; two public IPv4 at $0.005/h = $0.04; 16 GiB gp3 at $0.08/GiB-month over 730h = $0.0070; $0.03 estimated S3/DynamoDB allowance = ~$0.21 before tax/transfer/other usage. Public pricing references still support this estimate; EC2 rate corroborated by public price-list aggregators, not an authenticated account quote. AWS advertises T4g trial 750 shared hours/month through December 31, 2026; no assumption of eligibility, balance or coverage. If compute covered, ~$0.08 under the same assumptions. Stop does not eliminate storage charges. Target <$1, suggested $2 budget alert (not a cap); operator must inspect Billing/credits/quotas and confirm current account prices/eligibility before creating resources. Sources: [T4g offer](https://aws.amazon.com/ec2/instance-types/t4/), [VPC](https://aws.amazon.com/vpc/pricing/), [EBS](https://aws.amazon.com/ebs/pricing/), [regional EC2 price cross-check](https://www.economize.cloud/resources/aws/pricing/ec2/t4g.small/). No budget automation or billing change.

## Live smoke sequence (do not run before approval)

1. Doctor and offline regression; confirm local evidence backed up, credentials/permissions and cost; verify exact account with read-only STS locally.
2. Review AMI and AZ using read-only queries, private inputs and first saved plan. Expect 21 managed resource addresses, not 21 separately charged resources. No existing lab collisions.
3. Explicit approval of exact account, region, lab and plan hash; execute deploy, verify health/SSM and both artifact checks. No purchase during readiness.
4. Stop, start and connect smoke; close both tunnels and stop both EC2s. Attach local-app policy only to approved distinct principal. Managed one-repetition matrix, preserve/audit results; no automatic retry on divergence. Formal repetitions and EC2 demos require separate review. Do not run unnecessary repeat deployments.
5. Preserve evidence outside target, detach local app policy/revoke sessions, ensure writers stopped. Review destroy plan and object list, both hashes, execute authorized cleanup. Verify state/recorded resource absence, check Billing later. On failure stop verified hosts through recover if applicable, retain state/markers; never use blind force-unlock or recreate. Missing/untracked state requires manual reconciliation.

## Offline validation

```bash
bash -n scripts/aws-lab.sh && bash -n infrastructure/bootstrap-app.sh
python3 -B -m unittest discover -s scripts -p 'test_*.py'
```
Expected 109 Python tests (100 previous + 9 new), no real AWS/Terraform call. The Java/Terraform definitions are unchanged. Real provider JSON and IAM/SSM integration remain pending. This PR prepares the gate but does not approve a live run.

## Recorded offline validation

Maintainer terminal output on 2026-12-12: checkout of `feat/black-friday-lab-manager-integration`, already up to date (reviewed branch head `db4a6d7c9731b59f70f8ef620829cdf7aee020b4`, not independently printed by terminal). Both Bash syntax checks passed; unittest discovery ran 109 tests in 0.197 s, OK. Previous 105 Java and three mocked Terraform tests were not rerun; those components were unchanged. Cumulative validated automated tests: 217. Local doctor: Python 3.13.5, AWS CLI 2.36.18, Terraform 1.15.8, Java 25.0.5.1 LTS, Git 2.43.0, iproute2 6.1.0, Bash 5.2.21 all compatible. `session-manager-plugin: MISSING`; `LOCAL_PREFLIGHT FAILED session-manager-plugin`. Install the official Ubuntu x86_64 package and rerun doctor. No AWS identity, permissions, billing or live service behavior checked. At that point the PR remained draft until local preflight completion. No live authorization granted.

### Local prerequisite completion — 2026-12-13

The maintainer fast-forwarded the integration branch from db4a6d7 to b6291bf (documentation-only changes), then ran `bash scripts/aws-lab.sh doctor` twice. Both checks returned `LOCAL_PREFLIGHT OK`. Session Manager plugin 1.2.896.0 is now installed. The remaining reported versions were unchanged: Python 3.13.5, AWS CLI 2.36.18, Terraform 1.15.8, Java 25.0.5.1 LTS, Git 2.43.0, iproute2 6.1.0 and Bash 5.2.21. No new automated suite run was reported, so the cumulative validated count remains 217. This validates local executable/version prerequisites only, not AWS identity, permissions, billing, actual SSM connectivity or provider behavior. Ready for code merge; live execution authorization and account-specific permission review remain pending. No AWS resources provisioned.
