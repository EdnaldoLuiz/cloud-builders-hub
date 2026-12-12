# Managed matrix and evidence audit (6.3.3c)

Status: implemented and offline validation passed on 2026-12-12. Do not run against AWS yet. Terraform, operator/app IAM and authorized provisioning are still pending.

The managed matrix reuses the eight existing controlled plans. Smoke = one repetition (8 runs, 112 attempted purchases); formal = three (24 runs, 336 attempted purchases if completed). Local JVMs use managed DynamoDB; this is not the two-EC2 demonstration. The separate EC2 demonstration remains part of live validation. No local runner, purchase strategy or historical formal evidence changes.

The Python orchestrator holds the private shared lifecycle.lock for the entire matrix, validates Terraform outputs and live account, tables, tags and both stopped EC2s. The additional output assets_bucket_name must match the managed bucket in state, and get-bucket-tagging checks expected account ownership and exact lab tags. Operator and application profiles are separate and both verified. The application profile needs read-only table description/tag permissions and business operations; operator additionally needs s3:GetBucketTagging and fixture administration. Before each reset verify stopped EC2 and free local ports. The local lock only coordinates participating tools on this machine; operator must stop all other writers and must not manage from another machine.

The orchestrator requires clean checkout and Java 25, explicit confirmation account:us-east-1:lab and writer-stop acknowledgment. It invokes the existing Java harness with explicit managed settings, uses one immutable fixture transaction per run, records actual observations in private target/aws-experiment-evidence, and audits each run before continuing. Do not use Maven clean before backing up evidence outside target. Raw logs may contain account/resource identifiers or signed URLs: review and sanitize before sharing. Environment metadata records region, commit, capacity mode, SDK and local-JVM placement without publishing account IDs.

The durable matrix-in-progress marker in the private state directory is created before mutations. On successful completed and audited matrix it is removed. On any failure, interruption or divergence it remains, and fixture mutations/new matrices are blocked. The future lifecycle manager must honor this marker before deploy/start/stop/destroy, allowing only explicit recovery after confirming writers stopped and data reconciled. No automatic marker deletion on failure. Manual recovery procedure will be completed with the lifecycle manager. If a timeout leaves a write outcome unknown, do not infer success or failure from HTTP alone; preserve persisted data and reconcile.

The AWS auditor independently recomputes actual counts and invariants, checks metadata, baseline, snapshots, attempt sequence, child markers and the observed expected-outcome flag. A complete observation that differs from the local hypothesis is marked DIVERGED; the matrix stops and retains the prefix including that observation. A valid DIVERGED audit proves internal evidence consistency, not a passing hypothesis or production correctness. Incomplete/FAILED batches remain for manual investigation; they are not certified by this auditor. The original local auditor continues to reject managed observations. No retries or forced matching of local results.

Offline validation from lab directory:

```bash
python3 -B scripts/test_aws_matrix.py
python3 -B scripts/test_prepare_aws_experiment.py
python3 -B scripts/test_verify_evidence.py
```

Expected 12 new tests, 17 preparation tests, seven local auditor tests. No Java changes, so prior 105 Java tests remain unchanged. No real AWS or Terraform invocation in these tests. Live validation and integration of the lock/marker into the lifecycle manager remain prerequisites.

## Recorded offline validation

Maintainer-supplied terminal output on 2026-12-12 confirms checkout of `feat/black-friday-managed-matrix` (already up to date; reviewed PR head `35764bce7a1d07f1633e5d1ef35841fea8b1cbdf`, not independently printed by the terminal). The managed matrix/auditor suite passed 12 tests in 0.033 s, the preparation suite passed 17 tests in 0.004 s, and the local auditor suite passed seven tests in 0.024 s. Total: 36 passing Python tests; the unchanged 105 Java tests were validated previously, not rerun in this step. Cumulative validated automated tests: 141. No live managed matrix, actual AWS resource access, Terraform deployment or new local experiment execution is evidenced by this output. The synthetic evidence tests are not empirical AWS measurements. Step 6.3.4 must complete lifecycle and recovery integration before authorized live smoke validation.
