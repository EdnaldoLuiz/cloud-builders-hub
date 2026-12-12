# Reproduce the local Black Friday lab

Status: In progress — local smoke matrix and 81 Java tests validated; independent evidence audit and seven Python tests validated. Formal repetitions and managed AWS validation are separate stages.

## Prerequisites

Linux (the matrix uses Bash and iproute2's ss), Git, Java 25 JDK (Amazon Corretto recommended), Docker Engine with Compose v2, and Python 3.10+ for the optional read-only evidence audit. The first build/pull requires network access. No AWS account or real credentials are required. The Maven Wrapper pins Maven 3.9.11; the lab pins Spring Boot 4.0.10, AWS SDK BOM 2.59.16, DynamoDB Local 3.3.1 and AWS CLI 2.31.0.

From a clean checkout at the intended commit:

```bash
git clone https://github.com/EdnaldoLuiz/cloud-builders-hub.git
cd cloud-builders-hub/labs/black-friday-concurrency
java -version
./mvnw --version
docker compose version
python3 --version
docker compose up -d dynamodb-local
docker compose run --rm -T --no-deps aws-cli
```

The initializer creates missing tables and seed products without resetting existing data. Local credentials are dummy values, not AWS credentials. All server ports are loopback-only.

## Explore the storefront

Stop any other app instances first. Preserve evidence before cleaning or resetting.

```bash
./mvnw -DskipTests package
java -jar target/black-friday-concurrency-0.0.1-SNAPSHOT.jar
```

Open http://127.0.0.1:8080/ for DROP. Default strategy is transactional; select a different strategy at startup using LAB_PURCHASE_STRATEGY=naive, local-lock, conditional or transactional. The intentionally unsafe strategies are educational only. Stop the server with Ctrl+C. Do not use the storefront while experiments run.

## Regression tests and smoke matrix

With all application instances and other writers stopped, preserve previous evidence outside target before running clean. Use only this dedicated local dataset.

```bash
docker compose run --rm -T --no-deps experiment-data A --confirm-reset
RUN_DYNAMODB_LOCAL_TESTS=true ./mvnw clean verify
python3 -B scripts/test_verify_evidence.py
bash scripts/run-experiment-matrix.sh --confirm-reset 1
```

Expected: 81 Java tests and seven independent synthetic audit tests pass; eight experiment observations and MATRIX_COMPLETE. The matrix automatically starts/stops child JVMs and prepares the headphone dataset before every run. Do not run multiple matrices or other writers concurrently. A completed smoke batch is not the formal dataset.

The command prints its exact batch directory. Use that path (not an arbitrary newest directory):

```bash
python3 -B scripts/verify_evidence.py target/experiment-evidence/EXACT_BATCH_DIRECTORY
```

Expected smoke audit: EVIDENCE_VERIFIED phase=smoke runs=8 attempts=112 confirmed=17 out_of_stock=93 technical_failures=2. The two technical failures are intentionally induced duplicate-ID rejections. Unsafe strategy invariant violations are expected observations, not audit failures.

## Formal local execution (after approval of the local implementation)

Use the merged, clean commit; run the matrix with three repetitions:

```bash
bash scripts/run-experiment-matrix.sh --confirm-reset 3
```

Audit the exact formal batch directory with the same verifier. Expected if all hypotheses hold: 24 runs, 336 attempts, 51 confirmations, 279 explicit stock rejections, six intentional technical failures. These numbers are hypotheses, not formal observations. The script stops on divergence; preserve all completed and incomplete observations, investigate without selecting only matching runs. Record any deviations and distinguish reruns from original attempts.

## Preserve and review evidence

All generated batches are under ignored target/experiment-evidence. Copy the exact batch outside target before Maven clean; do not publish raw logs unreviewed. For example:

```bash
mkdir -p "$HOME/black-friday-evidence"
cp -a target/experiment-evidence/EXACT_BATCH_DIRECTORY "$HOME/black-friday-evidence/"
```

See [results organization](../experiments/results/README.md). The auditor checks CSV schemas, row counts, per-port assignment, HTTP outcome classification, order identity and baseline integrity, barrier arrivals, stock/invariant consistency, batch metadata and selected log markers. It does not cryptographically attest the files, prove that logs cannot be fabricated, inspect every raw log line, or establish natural race frequency. It is read-only and independent of the Java collector.

## Cleanup

Stop the storefront and any remaining experiment child JVMs. If an experiment was interrupted, verify processes have terminated before resetting. Preserve evidence first. Then:

```bash
docker compose down
```

This destroys the in-memory local dataset, including other seed products and their orders. Reinitialize on the next run. No managed AWS resources are created by these commands. Managed validation, IAM, cost estimate and teardown instructions will be documented before any cloud execution.
