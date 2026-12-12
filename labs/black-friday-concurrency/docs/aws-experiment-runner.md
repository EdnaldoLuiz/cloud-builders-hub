# Managed experiment runner (step 6.3.3a)

Status: implemented; local regression and smoke matrix passed on 2026-12-12. Read-only batch audit passed. Do not execute the managed runner yet. No AWS resources exist; fixture preparation, matrix orchestration, managed evidence audit and Terraform are subsequent steps.

The existing eight plans, HTTP runner, fixtures and invariant evaluation are reused. The default manual runner and original local matrix remain local; the cloud environment is selected explicitly, never inferred from ambient AWS credentials. A managed run requires an explicit named app profile, authorized account, lab resource configuration, confirmation and a dedicated existing run directory under target/aws-experiment-evidence. Parent snapshot client and child JVMs use the same named profile and resource names. The child application independently verifies STS identity and both table descriptions/tags before startup; no HTTP purchase is sent if preflight fails. Managed app startup requires DescribeTable/ListTagsOfResource in addition to normal business actions. STS GetCallerIdentity does not require an additional allow. The same preflight is used on EC2, using the explicit EC2 instance-profile provider if no application profile is set.

This is not Terraform ownership verification: the later manager must match state outputs, verify S3 ownership, stop all other writers and prepare fixtures. The guard does not make cross-account bucket access safe by itself. IAM remains the actual access boundary. No destructive reset code is included in this substep.

Managed evidence uses environment=aws-local-jvm, never local. The existing local auditor must reject managed data. The exact local hypothesis matcher is retained as an observation, not a cloud success requirement: a divergent complete run writes CSVs before stopping for reconciliation; incomplete/ambiguous runs are not silently repeated. A future managed audit distinguishes evidence integrity, expected-outcome match and actual invariants. A network timeout can leave a purchase outcome unknown even after child shutdown; reconcile persisted state before any reset. No performance claims.

Offline validation: preserve prior evidence outside target; with local fixture A and all writers stopped, run RUN_DYNAMODB_LOCAL_TESTS=true ./mvnw clean verify and python3 -B scripts/test_verify_evidence.py. Expected 105 Java tests (95 previous + 10 new) and seven Python tests. Run the local smoke matrix once after the regression suite to verify the shared runner still works. Managed tests use mock DynamoDB and synthetic settings only; no STS or live AWS calls are required. Do not activate the AWS profile or issue managed commands until preparation and lifecycle guardrails are complete.

## Recorded local validation

Maintainer-supplied terminal output: Maven BUILD SUCCESS, 105 tests, zero failures/errors/skips, executable JAR repackaged, total 10.273 s, completed 2026-12-12T16:39:28-03:00. Separate Python auditor unit suite: seven tests in 0.032 s, OK. The smoke matrix explicitly records tested commit `5e21b6f07d25d965de7c653c4f594a1ebee0ca73`, Java 25.0.5.1+2-LTS and Spring Boot 4.0.10. Batch `smoke-20261212T195120Z-4OMRyC`: eight runs, 12 child JVM starts, eight BUILD SUCCESS markers, MATRIX_COMPLETE, 112 attempts, 17 confirmations, 93 explicit out-of-stock rejections, two intentional HTTP 500 collision failures, zero unexpected technical failures. All eight summary rows match the planned hypotheses; all stock values are nonnegative, six runs avoid overselling, five preserve inventory balance, all baseline orders remain unchanged and confirmed IDs match persisted new orders. The two oversold units and one lost unit in the conditional collision are expected findings, not regressions. All three transactional runs preserve the invariants. EXP05b confirms ten orders, all on port 8081 in this run; this is not a performance or fairness result. Logs and summary were reviewed. The maintainer subsequently ran the read-only auditor against the existing batch:

```bash
python3 -B scripts/verify_evidence.py target/experiment-evidence/smoke-20261212T195120Z-4OMRyC
```

The maintainer supplied the successful result: `EVIDENCE_VERIFIED phase=smoke runs=8 attempts=112 confirmed=17 out_of_stock=93 technical_failures=2`. This verifies the batch using the existing local auditor; raw files were not independently transferred for review.

These are regression observations, not a replacement for the formal local dataset or evidence of managed AWS behavior. No AWS resources provisioned.
