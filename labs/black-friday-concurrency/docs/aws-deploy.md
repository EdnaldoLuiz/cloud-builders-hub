# Reviewed deployment and bootstrap (6.3.4b2)

Status: implementation present; offline validation pending. The deploy CLI is deliberately disabled until start/stop/connect/destroy and recovery are implemented and tested. Do not invoke the internal function manually, apply Terraform or access AWS. No infrastructure provisioned.

First deployment only. A plan ID and its full SHA-256 from PLAN_SAVED/PLAN_SHA256 must be explicitly approved, in addition to the exact account:region:lab confirmation. Recheck private state, plan manifest, committed configuration, input hashes, plan actions and actual Terraform plan variables; refuse existing state or a previous apply attempt. Recheck STS, collisions, reviewed AMI/AZ, local ports. Build a clean JAR in a private git archive of the reviewed lab subtree, preserving target evidence. Init the exact backend, recheck the plan, create lifecycle-in-progress and applied-once markers before apply, apply only the reviewed binary plan and back up state even on failure. No automatic rollback. On failure, leave markers and state for explicit recovery; fixture and matrix mutations also refuse lifecycle markers. No update or redeployment of an existing lab in this substep.

After apply, verify the complete Terraform inventory, table schema/tags and exact two EC2 identities; require running EC2s, verify bucket owner/name/tags, region, encryption, ownership controls, public block, versioning and TLS-only policy, wait for both SSM agents online. Upload the identical JAR at artifacts/<commit>/<sha256>.jar and four known images; conditional create only and compare S3 SHA-256 response. Seed missing products only; no automatic reset or purchases. Send one bounded AWS-RunShellScript command to exactly two instance IDs and poll individual invocations. No command resubmission on timeout; record command ID, preserve unknown outcome for reconciliation. Remote script checks account, ARM64, installs java-25-amazon-corretto-headless, downloads JAR using instance role and expected bucket owner, verifies SHA-256, creates root-owned artifact and systemd unit running as unprivileged drop-app with loopback address and transactional strategy. No static credentials or incoming port. Service enabled at boot; no restart loop. Health uses GET /api/lab/info and /api/products, not purchases. Both instances must return the exact readiness/checksum marker; record deployment metadata privately only after success. Raw logs and state are not public evidence.

The operator still requires exact IAM policy and authorized app identity setup; no permission elevation or app policy attachment is performed here. SSM permissions must allow SendCommand only for the lab instances and AWS-RunShellScript, DescribeInstanceInformation/ListCommandInvocations; S3 operator needs the read configuration checks and conditional PutObject to approved keys. AL2023 ships AWS CLI v2 and typically SSM Agent, but verify live. Corretto package availability, AMI, remote runtime, real AWS CLI and Terraform outputs remain subject to authorized validation. Source: [Corretto installation](https://docs.aws.amazon.com/corretto/latest/corretto-25-ug/amazon-linux-install.html), [AL2023 AWS CLI](https://docs.aws.amazon.com/linux/al2023/ug/awscli2.html), [SSM Run Command](https://docs.aws.amazon.com/systems-manager/latest/userguide/run-command.html).

Next: lifecycle stop/start/connect and destruction with explicit recovery, permission documentation and authorization before enabling deploy. A failed apply/bootstrap can retain billable resources; never infer cleanup from failure.

## Offline validation

```bash
bash -n scripts/aws-lab.sh infrastructure/bootstrap-app.sh
python3 -B scripts/test_aws_lab_deploy.py
python3 -B scripts/test_aws_lab.py
python3 -B scripts/test_aws_matrix.py
python3 -B scripts/test_prepare_aws_experiment.py
python3 -B scripts/test_verify_evidence.py
```

Expected 14 new Python tests plus 53 previous Python tests. Bash syntax check and mocked commands only. Do not invoke the bootstrap script itself. The SSM command ID is stored privately as last-ssm-command.json before polling; command timeout or failed bootstrap must be reconciled, not retried automatically.
