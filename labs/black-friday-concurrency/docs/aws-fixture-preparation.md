# Managed fixture preparation (6.3.3b)

Status: implemented and offline tests passed on 2026-12-12. Do not invoke live commands yet. Terraform and operator IAM are not implemented. The managed matrix is implemented separately; see [managed matrix](aws-matrix.md).

The Python standard-library tool scripts/prepare_aws_experiment.py is separate from the emulator's shell scripts. It uses AWS CLI v2, not boto3. The operator profile is distinct from the application profile. No new runtime dependency or purchase-algorithm change.

## Safety contract

The script requires explicit AWS_LAB_EXPECTED_ACCOUNT_ID, AWS_LAB_REGION=us-east-1, AWS_LAB_NAME, AWS_LAB_PROFILE and AWS_LAB_OWNER. It reads the actual local Terraform state using terraform show -json, checks account_id, region, lab_name, products_table_name, orders_table_name and instance_ids outputs against the root resource inventory, and verifies STS account, exact table ARNs, active on-demand schemas and ownership tags. Terraform configuration must supply these outputs and the same Name tags. State location is ~/.aws-lab/<account>/us-east-1/<lab>/terraform.tfstate, with private directories and state file; the same lifecycle.lock must be used by future lifecycle/matrix operations. State is not copied into evidence. AWS CLI commands use explicit regional HTTPS endpoints and the named operator profile with ambient AWS/TF variables removed. Default profile/SSO file locations are assumed; alternative configuration paths are not supported by this first version.

The read-only inspect operation requires the same ownership checks. Mutations require --confirm <account>:us-east-1:<lab> and --writers-stopped, plus free local application ports 8080 and 8081. For reset, both Terraform-owned EC2 instances must actually be stopped, with exact instance IDs and lab tags; other writers must be stopped by the operator. Seed is allowed during deployment before the applications start (EC2 need not be stopped); it only inserts missing catalog items conditionally, preserving existing stock. It never creates tables. The local lock does not protect against writers on other computers. No automatic recovery after ambiguous errors. Do not invoke other lifecycle commands concurrently.

## Scenarios

| Command | Result for headphone-001 |
| --- | --- |
| inspect | Consistent reads of product and target orders; not an atomic snapshot |
| seed | Insert only missing four catalog products, preserving existing stock |
| A | Stock 1, no target orders |
| B | Stock 10, no target orders |
| C | Stock 1, exact reserved collision order |

Reset uses one administrative DynamoDB transaction, not the purchase strategy. It conditionally adjusts stock, deletes only validated orders for headphone-001 and inserts the exact collision fixture for C when absent. It refuses foreign or altered reserved IDs, invalid items, more than 98 target orders, or excessive scan pagination. Conditional checks protect observed stock, product name and deleted orders' product/time; the fixture is retained if already correct for C. There is no table deletion, bulk unfiltered delete or stock reset for other catalog products. Separate post-transaction consistent reads verify the intended state. A timeout may leave transaction outcome unknown; stop and reconcile, never automatically rerun. The transaction is limited to 100 actions; a UUID client token is used once. GetItem and TransactWriteItems request consumed-capacity metadata so normal success with no item or other optional return fields still has a JSON response. This is deliberately separate from the workload and does not repair the intentionally unsafe purchase strategies.

Operator permissions must include DescribeTable/ListTagsOfResource, GetItem/Scan, PutItem/UpdateItem/DeleteItem scoped to lab tables and EC2 DescribeInstances for verification. The transaction is authorized through the underlying DynamoDB actions. Do not grant fixture administration to the application role. Actual policies will be implemented and tested during Terraform/live validation.

## Offline validation

From the lab directory, run:

```bash
python3 -B scripts/test_prepare_aws_experiment.py
python3 -B scripts/test_verify_evidence.py
```

Expected 17 new Python tests and seven existing Python tests. Tests inject a fake AWS client or mock command calls; no AWS credentials, Terraform installation or live resource are required. The 105 Java tests from the previous step remain unchanged. The actual CLI, Terraform JSON and DynamoDB transaction behavior still need an authorized live smoke test.

References: [Terraform JSON state representation](https://developer.hashicorp.com/terraform/internals/json-format), [AWS CLI endpoint configuration](https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-endpoints.html), [DynamoDB transactions](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/transaction-apis.html).

## Recorded offline validation

Maintainer-supplied terminal output on 2026-12-12 confirms checkout of `feat/black-friday-managed-fixtures` (already up to date; reviewed PR head `e5b57e6834e459316d988af9c2c806b9e21e237a`, not independently printed by the terminal). The preparation suite passed all 17 tests in 0.004 s; the existing evidence-auditor suite passed all seven tests in 0.024 s. The previously recorded local smoke batch was also re-audited successfully before switching branches: `EVIDENCE_VERIFIED phase=smoke runs=8 attempts=112 confirmed=17 out_of_stock=93 technical_failures=2`. The prior 105 Java tests remain unchanged and were not rerun in this step. Cumulative validated automated tests: 129 across the three suites. No live AWS API, actual managed reset, Terraform deployment or new experiment execution is evidenced by these results.
