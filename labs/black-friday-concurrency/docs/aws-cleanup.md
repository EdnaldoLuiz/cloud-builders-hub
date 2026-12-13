# Reviewed teardown and recovery (6.3.4b4)

Status: implementation present and offline validation passed on 2026-12-12. CLI deploy and cleanup require the exact live acknowledgment after operator permission review and explicit live approval; see [integration gate](aws-live-readiness.md). Do not run the internal functions manually. No AWS resources have been provisioned.

Two phases: destroy-plan and destroy. Both require exact account:region:lab, --writers-stopped, --evidence-backed-up and --accept-data-loss. The evidence acknowledgment means the maintainer has copied and verified the experiment evidence outside target and separately reviewed any confidential raw logs. The script does not assert that a backup exists simply because the flag was supplied. Before either command: close both tunnels, stop all writers, stop EC2s, detach the lab local-app managed policy from the external app identity, revoke/expire its temporary sessions, and ensure no external operator is making changes.

Use exact root resource addresses and state IDs, including partial state after failed apply. Reject unexpected resources, missing identity, nonprivate state, wrong account, ownership/tag mismatches, unexpected attached disks and any unexpected bucket keys/versioning/multipart uploads. Verify live EC2/EBS/network/table/bucket/IAM identity. A partial state without enough ownership evidence is a manual recovery case, not permission to infer ownership from tags. The destroy plan must cover precisely the managed state subset, only deletes, no replacements or structural drift (only verified EC2 stop/public address changes permitted). Review the saved plan privately, then approve its ID, plan SHA-256 and manifest SHA-256 (including reviewed object keys). Revalidate config, state, inputs, plan, marker hashes, inventory and exact object list. Empty only the reviewed bucket keys with expected bucket owner and verified delete response; apply the saved destroy plan. Preserve backups and recovery marker on any failure. No automatic destructive rollback or retry. State and evidence are not deleted from disk. After apply verify empty managed state, recorded EC2 termination/public IP absence, root EBS and network resources absent, named table/bucket/IAM resources absent, and tagged root volume check. Successful read-only listings are required; generic API errors are not absence. Billing may lag. Never claim a zero bill or no resources anywhere in the account.

Recovery: read-only inventory/status with missing-state warning; explicit --stop on a marked operation can stop verified state-owned instances even if bootstrap failed. It is cost containment, not verified graceful shutdown: acknowledge all writers stopped and evidence backup, close sessions, retain markers and backups. Does not start, reset, or delete. A full or partial lab with outstanding markers can enter destroy-plan/destroy with --recovery after reconciling actual state. The prior markers are archived privately before destructive operations. If the state is incomplete, stale, missing, or has untracked/orphaned resources, stop and reconcile via private backups, exact recorded IDs and AWS Console; import only known owned resources under review, never force-unlock or delete by tag. If a partial destroy leaves empty state but verification fails, use the saved recovery inventory for manual checks; no new lab creation. A successful destroy leaves the applied-once sentinel and state so the same directory cannot be silently reused. A new lab generation procedure will be reviewed separately if needed.

For matrix-only interruption: after stopping all writers, inspecting/preserving batch evidence, confirming actual persisted data, use --ack-matrix --writers-stopped --evidence-backed-up. Requires complete verified stopped lab and no lifecycle marker. Save current snapshot and original matrix marker privately before clearing it. No stock/order mutation. This is an explicit acknowledgment by the operator, not a claim that failed observations passed the hypothesis. Failed lifecycle operations are not automatically acknowledged for continued operation; prefer reviewed cleanup.

Future command shape (not yet authorized):
```bash
bash scripts/aws-lab.sh recover --confirm <account>:us-east-1:<lab>
bash scripts/aws-lab.sh destroy-plan --confirm <account>:us-east-1:<lab> --writers-stopped --evidence-backed-up --accept-data-loss
bash scripts/aws-lab.sh destroy --confirm <account>:us-east-1:<lab> --writers-stopped --evidence-backed-up --accept-data-loss --plan-id <id> --approve-sha256 <hash> --approve-manifest-sha256 <manifest-hash>
```
Use --recovery on both destroy phases only for reviewed outstanding markers. See [operator permissions](aws-operator-iam.md). 

References: [Terraform JSON plans](https://developer.hashicorp.com/terraform/internals/json-format), [destroy mode](https://developer.hashicorp.com/terraform/cli/commands/plan), [S3 DeleteObjects](https://docs.aws.amazon.com/AmazonS3/latest/API/API_DeleteObjects.html), [EC2 DescribeVolumes](https://docs.aws.amazon.com/AWSEC2/latest/APIReference/API_DescribeVolumes.html).

## Offline validation

```bash
bash -n scripts/aws-lab.sh && bash -n infrastructure/bootstrap-app.sh
python3 -B scripts/test_aws_lab_cleanup.py
python3 -B scripts/test_aws_lab_operations.py
python3 -B scripts/test_aws_lab_deploy.py
python3 -B scripts/test_aws_lab.py
python3 -B scripts/test_aws_matrix.py
python3 -B scripts/test_prepare_aws_experiment.py
python3 -B scripts/test_verify_evidence.py
```

Expected 17 new Python tests and 83 previous Python tests. All cloud/Terraform dependencies mocked. Live IAM, destroy JSON format, partial-state and cleanup behavior remain unvalidated. The operator permission inventory is intentionally not an applied policy. Do not enable the CLI until permissions, safety review and explicit live authorization are complete.

## Recorded offline validation

Maintainer-supplied terminal output on 2026-12-12 confirms checkout of `feat/black-friday-lab-manager-cleanup` (already up to date; reviewed PR head `c6af28e08c164bda70ea4220ae01a3c26b5c40e4`, not independently printed by the terminal). Both Bash syntax checks succeeded, followed by all 17 cleanup tests in 0.033 s, 16 operational tests in 0.108 s, 14 deployment tests in 0.059 s, 17 Lab Manager tests in 0.078 s, 12 managed matrix tests in 0.028 s, 17 managed preparation tests in 0.004 s and seven local auditor tests in 0.030 s. Total: 100 passing Python tests. The previous 105 Java and three Terraform mock tests were not rerun; those components were unchanged. Cumulative validated automated tests: 208. These tests use simulated dependencies for AWS and Terraform operations; no live provisioning, deletion, recovery or IAM validation is evidenced. The operator permission inventory remains a candidate, not an applied or verified policy. Deploy and cleanup CLI remain disabled pending integration/safety review, operator permissions and explicit live authorization.
