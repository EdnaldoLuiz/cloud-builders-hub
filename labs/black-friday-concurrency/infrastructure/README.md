# AWS lab infrastructure plan

Status: Planned — scope approved by the maintainer on 2026-12-12. No AWS resources provisioned. This is the implementation contract for step 6.3.1, not executable deployment instructions.

## Objective

Validate the behavior observed in the [formal local dataset](../experiments/results/local/formal/formal-20261212T125716Z-3fQwq4/README.md) against managed Amazon DynamoDB, and demonstrate the DROP application on two independent EC2 hosts. Keep the experiment about inventory consistency, not production availability, throughput or a catalogue of AWS services.

## Approved scope

One temporary CloudFormation stack, default name `drop-lab`, in us-east-1. Two t4g.small ARM64 instances (Amazon Linux 2023, Corretto 25), standard CPU credits, encrypted gp3 root volumes of 8 GiB each (increase only if AMI/runtime needs it), delete on termination. One dedicated VPC, one public subnet in one AZ, internet gateway, route table, automatic public IPv4 addresses, no Elastic IPs and one security group with no inbound rules. Outbound HTTPS and necessary DNS resolution support AWS APIs, package installation and Systems Manager. No NAT gateway, interface endpoints, load balancer, CloudFront, custom domain, SSH ingress or public HTTP ingress. Use IMDSv2 and default basic monitoring. This is a single-AZ disposable lab, not a production network design.

Two dedicated DynamoDB Standard tables, PAY_PER_REQUEST, string partition keys productId and orderId respectively; no sort keys or indexes. Use stack-scoped names (e.g. drop-lab-products and drop-lab-orders), encryption with AWS-owned keys, no streams, PITR, replication or extra backups. Prefer explicit deletion behavior for disposable data; no changes to unrelated tables. Any managed capacity limit, if introduced, must not distort the intended experiment.

One private stack-owned S3 bucket, generated globally unique name, Block Public Access enabled, bucket-owner-enforced ownership, SSE-S3, versioning not enabled, TLS-only policy. Use images/ for the four known WebP assets and artifacts/ for the versioned application JAR. No website hosting. EC2 downloads the same built JAR from S3; record SHA-256 before upload and verify after download. Use short-lived presigned GET URLs for known image keys only, generated on demand by the application with its runtime credentials; never persist them in evidence or logs. Local images remain packaged and local operation requires no cloud account. Avoid arbitrary object key signing. The application must not have permission to upload or delete objects.

CloudWatch uses native DynamoDB metrics (TransactionConflict, ConditionalCheckFailedRequests, ConsumedReadCapacityUnits, ConsumedWriteCapacityUnits, ThrottledRequests). Use relevant dimensions and UTC run window; aggregation and delivery delay mean metrics are supplemental, not per-request proof. No custom metrics, detailed EC2 monitoring, log shipping, dashboards or alarms required. Systems Manager agent, instance profile and outbound connectivity permit Run Command and Session Manager without inbound ports. Operator needs AWS CLI v2 and Session Manager plugin locally.

```mermaid
flowchart LR
    R[Local runner and browser] -->|SSM port forwarding| A[EC2 1]
    R -->|SSM port forwarding| B[EC2 2]
    A --> D[(DynamoDB Products and Orders)]
    B --> D
    A --> S[(Private S3)]
    B --> S
    D -. native metrics .-> C[CloudWatch]
    R -->|Managed API experiment mode| D
```

The managed experiment mode uses local application JVMs and the AWS database, not direct workload writes bypassing the purchase API. The EC2 demonstration uses two SSM tunnels, local 8080 and 8081 to remote loopback 8080 on each host. The existing HTTP runner can target these local ports for uninstrumented scenarios; do not expose or tunnel the controlled read barrier across hosts. No automatic remote barrier, distributed lock, ALB or infrastructure expansion in this scope.

## Experiment boundaries

1. Local formal observations remain immutable and associated with tested commit a552987. Regression test local behavior after changes.
2. Managed DynamoDB with local JVMs: propose all eight plans, three repetitions, using dedicated data and the same controlled interleaving/collision fixtures. Explicitly record the AWS region, app execution location, code version, SDK, table configuration, HTTP outcomes, persisted state and retry-related observations when available. Keep smoke and formal evidence separate. Managed-service transient errors may legitimately differ from local results; preserve divergent and incomplete runs. Do not silently repeat, force local expected counts or classify ambiguous outcomes as out of stock.
3. EC2 demonstration: EXP05a and EXP05b without test fixtures, via two independent tunnels to the same deployed artifact. Verify both distinct instance identities and selected strategy. EXP03 on separate EC2 hosts is optional and not required; a simultaneous client start alone cannot guarantee a lost update. Keep these observations separate from the managed local-JVM matrix. No new performance benchmark.

Only enable one set of writers at a time. Stop EC2 applications during managed local-JVM experiments; no storefront clicks or external writers during a run/reset. Administrative resets require a dedicated lab dataset and explicit confirmation. Never reuse local reset scripts against managed AWS.

## Identities and configuration contract

An existing authorized non-root operator uses an explicitly chosen named CLI profile, preferably temporary credentials via IAM Identity Center/assumed role; no access keys in the repository, stack parameters, user data, environment examples, CLI arguments or logs. Confirm STS caller account, explicit region, stack identity and ownership tags before any mutation. Do not assume the maintainer's account has any particular permissions or credits. Avoid ambient endpoint overrides; require AWS endpoints for cloud commands and loopback for local commands.

Provisioning identity: permissions necessary for CloudFormation and the resources in this stack, with IAM PassRole scoped to the lab instance role. Document concrete permissions and any IAM capabilities before deployment; do not grant AdministratorAccess as the default. Operator data preparation uses a separate explicitly selected profile/role where practical; scope writes/deletes to these two table ARNs and upload/delete to this bucket only. Local managed application processes use temporary credentials scoped to the same business operations as EC2. A separate local application profile may be needed; establish it before AWS validation. Do not share administrative credentials with the EC2 runtime.

EC2 role: Systems Manager managed-instance permissions plus DynamoDB GetItem/Scan on relevant tables, UpdateItem on products and PutItem on orders (including the underlying actions used by TransactWriteItems), and S3 GetObject restricted to images/ and artifacts/. No resource creation, table deletion, reset or bucket write permission. Allow condition-failure return values required by current error classification. No static keys on instances. Run the application as a dedicated unprivileged OS user with systemd so stop/start is predictable; bound to 127.0.0.1. Record runtime versions and use bounded readiness checks.

AWS profile configuration must require nonblank dedicated table names and explicit opt-in; local defaults stay Products and Orders. Do not expose table names or bucket configuration through arbitrary browser input. Local default remains transactional. Managed writes require guardrails beyond merely setting SPRING_PROFILES_ACTIVE=aws.

## Lifecycle command contract

The future single entry point is `bash scripts/aws-lab.sh <command>`. These commands are not implemented yet.

| Command | Behavior |
| --- | --- |
| plan | Local prerequisites, identity/region checks, template validation; preview a CloudFormation change set without executing it. Clean up unused previews. No billable workload resources created. |
| deploy | Explicit approval of account, region and stack; build locally, create/update reviewed stack, wait for completion, upload known assets/artifact, seed missing data only, bootstrap both EC2s using SSM and verify health. Existing stack must not duplicate or silently reset data. Refuse unexpected resource replacements or deletes without a new approval. |
| status | Read-only stack status, IDs, instance states, SSM readiness, table/bucket status and deployment summary. Distinguish absent, stopped, running, partial and failed. |
| stop | Stop the applications, then stop both stack-owned EC2s and wait. Preserve database, bucket and volumes. Report continuing storage charges. |
| start | Start existing stack-owned EC2s, wait for SSM and application health. Do not reseed or replace data. |
| connect | Open a foreground SSM port forwarding session to a selected stack instance, local port 8080 or 8081 to remote 8080; require Session Manager plugin. A second terminal opens the second tunnel. |
| destroy | Require exact account/region/stack confirmation, no active runs, evidence backup confirmation and ownership checks. Save inventory IDs, stop writers, empty only the verified stack-owned bucket, delete stack, wait and verify all billable resources are gone. |

Every command resolves resource IDs from CloudFormation outputs/resource inventory, not a broad search by tag. Refuse unrelated or unverified resources. Avoid concurrent lifecycle operations with a simple local lock; operator must not concurrently manage the same stack from another machine. Commands use bounded waits, explicit exit codes and clear failures; no blind retries of destructive operations. Do not report success on partial failure. CloudFormation rollback does not cover every post-stack SSM/upload failure: report the retained stack and require explicit cleanup; no automatic destructive rollback of experimental data. Bucket deletion needs empty objects (and versions/delete markers if unexpectedly enabled; fail safely rather than broad deletion). Root volume deletion, automatic IPv4 release, table absence, bucket absence and stack deletion are checked using the recorded resource IDs. Verify tagged orphaned resources separately, but never automatically delete tag matches. Check billing later because usage data can lag. Stop is not destroy; EBS/S3/DynamoDB storage may still incur charges.

## Tags

Apply the shared tags to the stack and explicitly to supported resources; set resource-specific Name tags, including EC2 root volume tag propagation. Some resources do not support tags. No credentials, personal data or account numbers in tag values.

| Key | Value |
| --- | --- |
| Project | black-friday-experiment |
| Application | drop |
| Environment | lab |
| Owner | ednaldoluiz (configurable public handle) |
| ManagedBy | cloudformation |
| Repository | cloud-builders-hub |
| Purpose | educational |
| Temporary | true |
| Name | resource-specific, e.g. drop-lab-app-01 |

Cost allocation tags require account-side activation and are not immediately available for historical filtering. Tags are for attribution, not authorization or the sole deletion selector. Do not modify unrelated account billing configuration automatically.

## Cost plan (2026-12-12, USD, us-east-1)

Target less than USD 1 total; proposed USD 2 budget alert, not a hard cap. Assume four hours with both instances running, 16 GiB gp3, two auto IPv4s, small synthetic dataset and artifact, no additional paid services. Use conservative on-demand estimate even if the account has benefits: t4g.small USD 0.0168/hour (planning reference, verify regional rate at deploy), IPv4 USD 0.005/hour, gp3 USD 0.08/GiB-month prorated over roughly 730 hours. Compute 0.1344 + IPv4 0.0400 + EBS 0.0070 + assumed 0.03 allowance for small S3/DynamoDB usage = about USD 0.21, before taxes and additional data transfer or billing effects. Allowance is not a guaranteed tariff or maximum. Verify live prices, AMI, available quotas, benefits and expected data transfer before deployment. The t4g.small trial advertises a shared 750 hours/month through 2026-12-31; do not assume eligibility or remaining hours. With compute covered, this model is about USD 0.08. Standard CPU credits prevent surplus CPU-credit charges at the cost of potential throttling. No reliance on trial beyond its published end date.

Prepare and test everything offline before launching; stop unused compute, prefer destroy after each completed session once evidence is preserved. Document final observed cost if available. No guarantee of zero cost.

## Implementation gates

| Step | Deliverable | Acceptance |
| --- | --- | --- |
| 6.3.1 | Approved architecture and lifecycle contract (this document) | Scope recorded, no provisioning |
| 6.3.2 | Configurable table names, explicit managed profile safeguards, S3 images | Local defaults and tests preserved; AWS-specific configuration tests without network |
| 6.3.3 | Managed runner, dedicated preparation and separate evidence/audit path | Local regressions, synthetic AWS evidence tests; no managed writes yet |
| 6.3.4 | CloudFormation and lifecycle manager/bootstrap | Static template/script checks, mocked lifecycle failure/safety tests, documented exact IAM requirements and cleanup |
| 6.3.5 | Approved live smoke validation | Confirm identity/cost/plan, provision with explicit authorization, inspect SSM/runtime/health and managed data, verify cleanup |
| 6.4 | Managed matrix and EC2 demonstrations | Preserve actual observations, audit and report deviations |
| 6.5 | Evidence and teardown | Reviewed public datasets, cost/cleanup records, no sensitive raw logs |

No live AWS calls or provisioning are authorized by approval of this plan. Later execution requires explicit approval; use local/static tests first.

## Official references (reviewed 2026-12-12)

- [EC2 T4g and trial](https://aws.amazon.com/ec2/instance-types/t4/) and [EC2 pricing](https://aws.amazon.com/ec2/pricing/on-demand/).
- [IPv4 pricing](https://aws.amazon.com/vpc/pricing/), [EBS pricing](https://aws.amazon.com/ebs/pricing/), [DynamoDB pricing](https://aws.amazon.com/dynamodb/pricing/), [S3 pricing](https://aws.amazon.com/s3/pricing/).
- [Corretto 25 on Amazon Linux](https://docs.aws.amazon.com/corretto/latest/corretto-25-ug/amazon-linux-install.html).
- [Session Manager prerequisites](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-prerequisites.html) and [port forwarding sessions](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-working-with-sessions-start.html).
- [IAM with DynamoDB transactions](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/transaction-apis-iam.html).
- [CloudFormation tags](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-properties-resource-tags.html), [EC2 resource](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-ec2-instance.html), [S3 bucket resource](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-s3-bucket.html), [deployment validation](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/validate-stack-deployments.html).
