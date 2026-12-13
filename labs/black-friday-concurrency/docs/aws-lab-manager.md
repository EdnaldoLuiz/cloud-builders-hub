# AWS Lab Manager — private state and plan (6.3.4b1)

Status: implemented and offline validation passed on 2026-12-12. Do not invoke live plan/status yet; no AWS resources have been provisioned. The plan command is implemented and [operational commands](aws-operations.md) extend status, start, stop and connect and passed offline validation. The separate [deployment implementation](aws-deploy.md) passed offline validation but its CLI now requires explicit live acknowledgment after operator permission review; see [cleanup](aws-cleanup.md).

The Bash entry point scripts/aws-lab.sh delegates to Python 3.10+ standard library (already used by the managed matrix). The command consumes explicit AWS_LAB_* environment variables from the operator configuration contract; it does not source a shell file or accept access keys. No actual account ID belongs in Git. It checks exact account/region/lab confirmation for plan and STS non-root identity for live queries. It shares the existing lifecycle.lock with fixture and matrix tools. Only the manager may acquire that lock before initial state exists; existing fixture/matrix calls still require state. Private state, inputs, backup and saved plans are outside the repo/target under ~/.aws-lab/<account>/us-east-1/<lab>. Use umask 077 and owner-only files/directories. No state migration, force-unlock or remote backend.

A first plan requires --new-lab and explicit --ami and --az. It checks selected Amazon AL2023 ARM64 image, root size <=8 GiB and t4g.small offering in the chosen AZ (offering is not capacity guarantee). It checks existing named tables, instances, VPC, S3 bucket prefix, IAM role/profile/policy before creating private inputs; absence of these matches is not proof against arbitrary renamed/untagged resources. Operator must independently confirm this is a new lab. Persist the random suffix, AMI and AZ so they never silently change. Missing state after apply or backup creation is a recovery error, not permission to recreate. The later apply implementation must create an applied-once sentinel before its first attempt.

Plan checks clean Git checkout and exact Terraform root configuration files; rejects automatic tfvars or unexpected override files, ambient AWS/TF variables, unresolved recovery markers and repository-local state. Init uses the explicit local path and committed dependency lock. The private inputs JSON is the explicit var-file. It saves a plan, checks its complete root resource inventory and actions, refuses deletion/replacement and unexpected creates on existing state, and displays the actual saved plan. A manifest records the exact confirmation, configuration commit/file hashes, input/state/plan SHA-256 and action counts. The deployment module revalidates these before executing that exact plan; live deploy requires explicit live acknowledgment. Do not publish plan JSON, private inputs or state. Use the default trusted AWS and Terraform configuration files; no custom endpoints or provider mirrors. Explicit AWS CLI HTTPS endpoints and AWS provider allowed_account_ids protect against accidental account selection. Later live setup must review shared profile and Terraform CLI configuration, identity and exact operator permissions.

Status without state never claims cloud absence. The operational extension verifies tables, EC2s, bucket and SSM availability and supports an explicit HTTP/checksum probe. Partial-state recovery and reviewed destruction passed offline validation; live CLI requires explicit live acknowledgment after integration and permission review.

Future plan command shape (do not run yet):
```bash
bash scripts/aws-lab.sh plan --new-lab --ami <reviewed-ami-id> --az <reviewed-az> --confirm <account>:us-east-1:<lab>
bash scripts/aws-lab.sh status
```

Offline validation from the lab directory:

```bash
bash -n scripts/aws-lab.sh
python3 -B scripts/test_aws_lab.py
python3 -B scripts/test_aws_matrix.py
python3 -B scripts/test_prepare_aws_experiment.py
python3 -B scripts/test_verify_evidence.py
```

Expected 17 new tests and the existing 36 Python tests. The tests mock cloud and Terraform commands. No AWS credentials required. The new initial-collision listings require read permissions to DynamoDB ListTables, EC2 DescribeImages/DescribeInstanceTypeOfferings/DescribeInstances/DescribeVpcs, S3 ListAllMyBuckets and IAM ListRoles/ListInstanceProfiles/ListPolicies; full operator policy is still pending. These are read-only calls, not authorization to create resources.

References: [Terraform plan](https://developer.hashicorp.com/terraform/cli/commands/plan), [init](https://developer.hashicorp.com/terraform/cli/commands/init), [local backend](https://developer.hashicorp.com/terraform/language/backend/local), [JSON format](https://developer.hashicorp.com/terraform/internals/json-format).

## Recorded offline validation

Maintainer-supplied terminal output on 2026-12-12 confirms checkout of `feat/black-friday-lab-manager-plan` after moving the previously untracked, locally generated Terraform dependency lock file aside (branch already up to date; reviewed PR head `e5748839da2b64462360266bd4e4318060ef3f4e`, not independently printed by the terminal). The Bash syntax check succeeded, followed by all 17 Lab Manager tests in 0.012 s, 12 managed matrix tests in 0.026 s, 17 managed preparation tests in 0.005 s and seven local auditor tests in 0.028 s. Total: 53 passing Python tests. The previous 105 Java and three Terraform mock tests were not rerun; these components were unchanged. Cumulative validated automated tests: 161. No actual AWS API calls, Terraform plan/apply, cloud resource creation or managed workload execution is evidenced by this output. Live plan JSON/schema and permissions still require authorized validation.
