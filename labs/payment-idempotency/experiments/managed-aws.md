# Optional managed DynamoDB cross-check

Status: 18/18 cases verified in the [recorded managed run](evidence/aws-2026-12-28/README.md); all four temporary tables were deleted. This changes only the backing database to Amazon DynamoDB in us-east-1. API and simulated provider still run in separate loopback JVMs. It is not a multi-host or real payments test. We select six contrasts (18 cases at three repetitions):

| Scenario | Compared strategies |
| --- | --- |
| E03 concurrent same key | S02 / S03 |
| E07 lost provider response after charge | S04 / S05 |
| E08 process kill and restart after provider charge | S04 / S05 |

## Prerequisites and authorization

Java 25, Python 3, AWS CLI v2, both built executable JARs, ports 8081/8082 free. Use a **temporary, least-privilege role** in a sandbox AWS account; ensure the session has at least 20 minutes remaining. Do not use the DROP role, long-lived credentials or a production account. AWS CLI `configure export-credentials` is used in memory to give both JVMs and all CLI requests the same verified temporary identity. Use [the role policy example](managed-policy.json) as a starting point; replace ACCOUNT_ID with the intended account and have an authorized administrator attach it to the designated role. No IAM resources are created by the runner.

The runner verifies STS account identity before creating anything. It creates four uniquely named on-demand tables with prefix `PaymentIdemLab-<random-id>-`, never reuses existing tables, and deletes only tables whose creation it acknowledged. No EC2, VPC, public endpoints, payment providers, or IAM resources are provisioned. Managed requests and storage may incur charges; see [DynamoDB pricing](https://aws.amazon.com/dynamodb/pricing/). The selected region is intentionally fixed. CI never executes this mode.

From the lab root:

```bash
(cd payment-provider && ./mvnw clean package)
(cd payment-api && ./mvnw clean package)
# Set these locally (do not commit or share the account number or credentials).
read -r -p 'AWS CLI role profile: ' LAB_PROFILE
read -r -p 'Expected AWS account ID: ' LAB_ACCOUNT
python3 experiments/run.py \
  --managed-profile "$LAB_PROFILE" \
  --expected-account "$LAB_ACCOUNT" \
  --confirm-managed --repetitions 3 \
  --output "experiments/out/aws-$(date -u +%Y%m%dT%H%M%SZ)"
```

The profile must resolve to fresh temporary credentials; log in beforehand if necessary. The confirmation flag acknowledges creation and deletion of disposable billable tables. If a test produces an unexpected result, the runner preserves completed cases, exits nonzero and still attempts teardown. Do not repeat blindly if the evidence differs. The default local execution does not require AWS credentials.

## Evidence and cleanup

The same JSON, CSV and process logs are saved, plus `managed-tables.json`, which lists exact table names and lifecycle states (no credentials or account IDs). Keep this directory until cleanup has been verified. Success requires all acknowledged tables to be deleted and deletion waiters to finish. The manifest may reflect unconfirmed create/delete operations after an interruption, permission error, session expiry, or network outage. A forced process termination may bypass cleanup entirely.

In that case, verify the expected account with `aws sts get-caller-identity --profile "$LAB_PROFILE" --region us-east-1` and inspect each **exact** name from the manifest in DynamoDB in us-east-1. Confirm it belongs to this disposable run before deleting it. Never delete by wildcard. Use `aws dynamodb delete-table --table-name "$TABLE_NAME" --profile "$LAB_PROFILE" --region us-east-1` followed by `aws dynamodb wait table-not-exists --table-name "$TABLE_NAME" --profile "$LAB_PROFILE" --region us-east-1`. Renew the role session if needed. Do not commit credentials or unsanitized AWS logs. No claim about managed behavior is supported until this run completes and its evidence is reviewed.

References: [AWS CLI export-credentials](https://docs.aws.amazon.com/cli/latest/reference/configure/export-credentials.html), [DynamoDB CreateTable](https://docs.aws.amazon.com/cli/latest/reference/dynamodb/create-table.html), [DeleteTable](https://docs.aws.amazon.com/cli/latest/reference/dynamodb/delete-table.html).
