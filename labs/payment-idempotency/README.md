# Payment Idempotency Lab

Status: In progress — local DynamoDB setup and naive S01 baseline implemented. Protected strategies, formal experiments and managed-AWS validation remain pending.

## Problem and learning objective

A customer submits a simulated payment. The response is lost, so the customer or client retries. Can the same payment intent result in two charges? How does the answer change when the charge takes place in an independent service?

This lab is part of *Beyond the Happy Path*. It explores request identity, atomic persistence, concurrency, ambiguous outcomes and recovery. It is intended for beginner-to-intermediate backend and cloud builders. It uses synthetic data only and never processes real money.

### Business invariants

- Within the documented retention and identity scope, one payment intent must produce at most one effective charge.
- Distinct payment intents must be allowed, even when their payloads are identical.
- A reused key with incompatible data must be rejected.
- If an outcome is unknown, the final strategy should allow recovery with the same stable identity, provided the simulated provider supports that contract and becomes available.

Safety (no duplicate charge) and recovery (eventual confirmation under stated conditions) are separate properties.

## Planned scope and architecture

A small payment API first processes simulated payments locally. A later milestone introduces a separate mock payment provider over HTTP, with its own persistent charge records. No authentication, real card data, refunds, catalog, messaging or real payment integration is in scope. A minimal checkout and evidence view may be added after the core experiments work.

```mermaid
flowchart LR
    C[Client / experiment runner] --> A[Payment API]
    A --> I[(Local payment records)]
    A -. Later: HTTP .-> P[Simulated provider]
    P --> L[(Provider charge records)]
```

Planned technologies: Java 25, Spring Boot, Maven Wrapper, AWS SDK for Java v2, DynamoDB Local, Amazon DynamoDB and a temporary EC2 deployment. Docker Compose will support local execution. The provider's records remain logically independent of the API's transaction boundary. No AWS resources are required for the bootstrap.

### Planned strategies

| ID | Strategy | Hypothesis to test |
| --- | --- | --- |
| S01 | Naive | Each request can create a new local charge. |
| S02 | Check then act | A prior lookup may prevent sequential duplication but has a race under concurrent requests. |
| S03 | Atomic idempotency | Conditional writes or a local transaction can protect the identity and the effect together. |
| S04 | Local protection only | An ambiguous external charge cannot be made safe merely by protecting local records. |
| S05 | End-to-end idempotency | Persisting a stable provider-side identity before attempting a charge and reusing it during recovery can prevent duplicate provider effects under the simulated contract. |

For identity-based strategies, the client reuses one key for one intent; a fingerprint checks equivalent payloads rather than identifying new intents. The distributed API must not hold a local database transaction across a remote call. An unknown outcome remains pending until a definitive result can be obtained. The provider must enforce identity atomically with its charge record in S05.

### Planned experiments

| ID | Scenario |
| --- | --- |
| E01 | Sequential duplicate requests |
| E02 | Lost response after the local commit |
| E03 | Concurrent requests with the same key |
| E04 | Same key, incompatible payload |
| E05 | Distinct keys, identical payloads |
| E06 | Provider failure before charging |
| E07 | Lost provider response after charging |
| E08 | API interruption after the provider confirms, before the API persists confirmation |

Faults will be injected only in the isolated lab. We will compare persisted effects independently of HTTP status, and capture requests, provider attempts, charge identifiers, recovery outcomes and invariant violations. The strategy expectations above are hypotheses. The integration test exercises the S01 sequential-duplicate case; the detailed experiment runner and formal evidence will be introduced in subsequent milestones.

## Local setup and S01 baseline

Prerequisites: Java 25, Docker with Compose v2, and access to Maven Central and the container registries. Maven Wrapper 3.3.4 pins Maven 3.9.11. The lab uses Spring Boot 4.0.10, AWS SDK BOM 2.59.16, DynamoDB Local 3.3.1 and AWS CLI 2.31.0.

Run from the repository root:

```bash
cd labs/payment-idempotency
docker compose up -d dynamodb-local
docker compose run --rm -T --no-deps aws-cli
cd payment-api
RUN_DYNAMODB_LOCAL_TESTS=true ./mvnw clean verify
./mvnw spring-boot:run
```

On Windows, use `mvnw.cmd` and set the integration-test environment variable using the shell's syntax. Without that variable, the context smoke test still runs but the DynamoDB integration tests are skipped. The local API defaults to loopback port 8081 and the database to loopback port 8001, avoiding the DROP lab's default ports. The local profile explicitly uses dummy credentials and a loopback endpoint. A managed-AWS profile is not implemented yet.

### Data model and API

`PaymentLabCharges` is a dedicated table with string partition key `chargeId`. Each item represents one effective simulated charge: `chargeId`, `intentKey`, `amountMinor` (integer cents), `currency` (USD) and UTC `createdAt`. There is no idempotency record yet. The conditional insert protects the unique charge ID from overwrites, not the payment intent from repetition.

| Method | Contract |
| --- | --- |
| POST /api/payments | Required Idempotency-Key header (1–128 nonblank characters), JSON positive amountMinor and USD currency; 201 and Location after persistence. |
| GET /api/payments/{chargeId} | Consistent read of a charge; 200 if found, 404 otherwise. |

The naive strategy deliberately creates a different charge ID for each accepted request; the supplied key is recorded only for observation. This is not a production payment API and must not be exposed publicly.

### Reproduce sequential duplication

With the API running, execute the same request twice, without changing the key:

```bash
key="$(cat /proc/sys/kernel/random/uuid)"
for attempt in 1 2; do
  curl -i -X POST http://127.0.0.1:8081/api/payments \
    -H 'Content-Type: application/json' \
    -H "Idempotency-Key: $key" \
    -d '{"amountMinor":4990,"currency":"USD"}'
done
```

Expected: two 201 responses and two distinct charge IDs. The automated integration test independently reads both DynamoDB records and counts the charges for the key after both requests complete, demonstrating the baseline violation rather than relying on HTTP status alone. A second test checks that an invalid amount is rejected without creating a charge. This is a smoke/integration check, not the full E01–E08 formal experiment matrix.

## Results, costs and cleanup

Formal experiment results remain pending. GitHub Actions runs the context smoke test and local HTTP/DynamoDB integration tests on Java 25 using the dedicated Compose service. No real payment data, real AWS credentials or managed AWS resources are involved. For local cleanup, stop the API and run `docker compose down -v` from the lab root. DynamoDB Local runs in memory; stopping the database discards the lab data. Future managed-AWS validation will have separate setup, permissions, cost and teardown instructions. Production authentication and tenant isolation are outside the experiment; the final strategy will not claim universal exactly-once delivery.

## References

- [Amazon Builders' Library — Making retries safe with idempotent APIs](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/)
- [Amazon DynamoDB transactions](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/transaction-apis.html)
