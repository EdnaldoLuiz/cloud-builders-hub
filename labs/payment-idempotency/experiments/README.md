# Local formal experiment runner

This is a reproducible controlled experiment, not a performance benchmark. It runs all eight scenarios over the applicable strategies (17 combinations, three repetitions by default: 51 cases). Every case uses fresh synthetic payment intent keys and reads the local and provider ledgers independently with consistent reads after requests finish. Amounts are integer US cents. Unsafe baseline duplicate effects are expected observations, not failed tests.

Prerequisites: Linux/macOS, Java 25, Python 3, AWS CLI v2, Docker Compose, the lab's initialized DynamoDB Local and both executable JARs. From the lab root, with API and provider ports free:

```bash
docker compose up -d dynamodb-local
docker compose run --rm -T --no-deps aws-cli
(cd payment-provider && ./mvnw clean package)
(cd payment-api && ./mvnw clean package)
python3 experiments/run.py --repetitions 3 --output "experiments/out/run-$(date -u +%Y%m%dT%H%M%SZ)"
docker compose down -v
```

The runner launches only dedicated child JVMs bound to loopback. E03 arms a two-caller barrier after both protected strategies observe a missing key. E08 deliberately pauses only the lab API after provider confirmation, kills that exact child process, verifies durable PENDING intent and one provider effect, restarts with the same strategy, and retries with the original key. No managed AWS resources or real money are involved. Fault injection is enabled only on the child processes. Never expose them publicly.

The output contains environment metadata, raw HTTP responses, independent ledger rows, provider call counts, restart evidence, a CSV summary, and logs. E02/E07 use actual response deadlines rather than a synthetic status alone. The runner exits nonzero if any observation differs from its predefined hypothesis, preserving partial evidence. GitHub Actions uploads the complete run directory as an artifact.

## Recorded evidence and managed cross-check

[Verified local aggregate](evidence/local-2026-12-27/README.md). The local mode remains the default, including CI. For the smaller, explicitly authorized managed DynamoDB matrix, see [managed AWS instructions](managed-aws.md) and the [recorded 18/18 results and teardown manifest](evidence/aws-2026-12-28/README.md).
