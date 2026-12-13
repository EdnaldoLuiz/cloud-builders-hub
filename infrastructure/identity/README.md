# Black Friday identity bootstrap

Minimal persistent IAM setup for this article; separate Terraform state from the disposable lab. No users, keys, changes to existing users/groups or automatic application-policy attachment. Creates two roles, two runtime boundaries, one inline operator policy, one EC2 operator managed policy and its attachment (seven managed resources). Trust is the explicitly approved existing IAM user in the expected account. The app role has no business permissions until an authorized administrator attaches the lab-created local-app policy; its boundary limits that policy. The EC2 role must use the separately created EC2 boundary. The operator cannot edit boundaries or attach arbitrary policies to the EC2 role. The operator is not a general SBGL administrator.

Candidate scoped policy, not proof of complete least privilege or verified provider permissions. EC2 creation requires some regional multi-resource permissions, discovery includes EC2 Describe* and wildcard resources, and some APIs/SSM conditions may require narrowly reviewed corrections after live testing. Tags and boundaries mitigate risk but are not full account isolation. Use only the approved disposable lab, reviewed plans and single operator. No account-side action performed by this PR.

## Offline test first

From repository root:
```bash
terraform -chdir=infrastructure/identity init -backend=false -input=false -lockfile=readonly
terraform -chdir=infrastructure/identity validate
terraform -chdir=infrastructure/identity test
terraform -chdir=labs/black-friday-concurrency/infrastructure fmt -check -recursive
terraform -chdir=labs/black-friday-concurrency/infrastructure validate
terraform -chdir=labs/black-friday-concurrency/infrastructure test
```
No live plan/apply until approved. Both roots use the same already generated provider lock; identity JSON configuration is native Terraform syntax.

## Later approved bootstrap (not yet authorized)

Use a separate SDK-compatible profile with credential_process pointing to the existing browser-login profile. Do not run export-credentials directly or print its output. Check AWS CLI STS identity with account numbers masked. Configure private state outside repository and lab state (e.g. ~/.aws-lab-identity/<account>/terraform.tfstate, chmod 700 directory, umask 077). Supply account and exact trusted user ARN privately; never commit account IDs, plan/state files or credentials. Save and review a plan with exactly seven creations, no changes/deletes, then apply only the reviewed plan after explicit approval. Keep identities/boundaries until the lab is destroyed. Do not use root or grant AdministratorAccess to operator. Actual lab name drop-lab in us-east-1.

After bootstrap, configure role profiles using source_profile=sbgl-bootstrap-tf, role_arn from reviewed outputs, role_session_name=drop-lab-operator or drop-lab-app, duration_seconds=3600. No static keys. Verify distinct STS role identities before live lab execution. Administrator attaches exact lab-created local-app policy to drop-lab-app after deploy and detaches it before destroy; no other attachments. Log out of bootstrap when not needed, reauthenticate privately for attachment/detachment.

References: https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-sign-in.html ; https://docs.aws.amazon.com/IAM/latest/UserGuide/access_policies_boundaries.html ; https://docs.aws.amazon.com/ec2/latest/devguide/ExamplePolicies_EC2.html ; https://docs.aws.amazon.com/systems-manager/latest/userguide/getting-started-restrict-access-examples.html .

## Recorded offline validation — 2026-12-13

Maintainer terminal output confirms the identity root initialized using the pinned AWS provider 6.74.0 (HashiCorp-signed), validated successfully, and passed its dedicated_roles mocked Terraform test. The lab root passed recursive formatting, validation and all three mocked Terraform tests (approved_scope, reject_other_region, reject_invalid_account), including the EC2 boundary assertion. Four Terraform tests passed in total, one newly added. The previous 105 Java and 109 Python tests were not rerun; cumulative distinct validated tests: 218. Reviewed source head d6609a44fd233d653a4a17d837cdea2259d58008; the terminal did not independently print the full hash. No live IAM creation, provider permissions or cloud execution verified. The selected existing administrative IAM identity was confirmed through the maintainer's prior read-only CLI queries; no credentials or account identifiers are recorded here. Ready for code merge, then review an explicitly saved private identity plan before any apply.
