# Payment Idempotency Lab

Status: Five strategies implemented; 51 controlled local cases and 18 managed DynamoDB cross-check cases verified and recorded.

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
    A -->|HTTP| P[Simulated provider]
    P --> L[(Provider charge records)]
```

Planned technologies: Java 25, Spring Boot, Maven Wrapper, AWS SDK for Java v2, DynamoDB Local, Amazon DynamoDB. The managed cross-check retains the two loopback JVMs; EC2 is not required to test the persistence boundary. Docker Compose will support local execution. The provider's records remain logically independent of the API's transaction boundary. No AWS resources are required for the bootstrap.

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

Faults will be injected only in the isolated lab. We will compare persisted effects independently of HTTP status, and capture requests, provider attempts, charge identifiers, recovery outcomes and invariant violations. The strategy expectations above are hypotheses. The local integration suite covers sequential duplication, deterministic contention, payload conflict and separate intents; the formal runner independently verifies persisted effects in the selected matrix.

## Local setup and strategies S01–S03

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

On Windows, use `mvnw.cmd` and set the integration-test environment variable using the shell's syntax. Without that variable, the context smoke test still runs but the DynamoDB integration tests are skipped. The local API defaults to loopback port 8081 and the database to loopback port 8001, avoiding the DROP lab's default ports. The local profile explicitly uses dummy credentials and a loopback endpoint. The managed profile is explicitly opt-in; see [managed cross-check](experiments/managed-aws.md).

### Data model and API

`PaymentLabCharges` is a dedicated table with string partition key `chargeId`. Each item represents one effective simulated charge: `chargeId`, `intentKey`, `amountMinor` (integer cents), `currency` (USD) and UTC `createdAt`. The conditional insert protects the charge ID from overwrites. A separate `PaymentLabIntents` table uses string partition key `intentKey`, and stores a canonical request fingerprint and the original charge ID. For this fixed payload, the fingerprint directly compares currency and integer amount. The lab has a single identity scope and no TTL. Do not reuse keys when switching between experiment strategies.

| Method | Contract |
| --- | --- |
| POST /api/payments | Required Idempotency-Key header (1–128 nonblank characters), JSON positive amountMinor and USD currency; 201 and Location after persistence. |
| GET /api/payments/{chargeId} | Consistent read of a charge; 200 if found, 404 otherwise. |

Select the strategy at process startup using `LAB_PAYMENT_STRATEGY`: `naive` (S01), `check-then-act` (S02), or `atomic` (S03, default). Unknown strategies fail startup. S01 deliberately creates a new charge for every request. S02 reads the intent with a consistent read, then writes the charge and intent separately; two callers may both see an absent record. S03 conditionally inserts both records in one DynamoDB transaction and replays the winning charge. For S02 and S03, the same key with an incompatible payload is rejected with 422, and a matching replay returns the original 201 receipt and Location. S03 bounds contention retries and returns 503 if the outcome remains unresolved after retries; a caller must reuse the same key. This is not a production payment API and must not be exposed publicly.

### Reproduce sequential duplication

Start the API with `LAB_PAYMENT_STRATEGY=naive ./mvnw spring-boot:run`. Execute the same request twice, without changing the key:

```bash
key="$(cat /proc/sys/kernel/random/uuid)"
for attempt in 1 2; do
  curl -i -X POST http://127.0.0.1:8081/api/payments \
    -H 'Content-Type: application/json' \
    -H "Idempotency-Key: $key" \
    -d '{"amountMinor":4990,"currency":"USD"}'
done
```

Expected: two 201 responses and two distinct charge IDs. The automated integration test independently reads both DynamoDB records and counts the charges for the key after both requests complete, demonstrating the baseline violation rather than relying on HTTP status alone. An additional test checks that an invalid amount is rejected without creating a charge. Restart with `LAB_PAYMENT_STRATEGY=check-then-act` or `LAB_PAYMENT_STRATEGY=atomic` and generate a fresh key to compare sequential replay. The integration tests synchronize both concurrent requests immediately after the initial intent lookup using a test-only barrier. They check that S02 creates two records under the induced race while S03 creates one. They also check incompatible payloads and independent equal-valued intents under S03. These are smoke/integration checks, not formal E01–E08 measurements. E02 is also exercised by a real client-side timeout after the local commit; formal observations are recorded below.

## Distributed strategies S04–S05

The independent Spring Boot provider has its own simulated effect table `PaymentLabProviderCharges`, keyed by chargeId. Its loopback HTTP port is 8082. The API uses a separate `PaymentLabExternalIntents` table to durably claim a key before an HTTP request; its immutable provider key, fingerprint, mode and PENDING/SUCCEEDED state are saved independently from the provider. The local confirmation and receipt are written atomically after receiving a provider response. No transaction spans HTTP.

Both strategies use the same workflow. In S04 (`external-unprotected`), the API does not send a provider idempotency key. The provider creates a new random charge ID each time. In S05 (`external-protected`), the API sends the persisted provider key; the provider conditionally inserts its charge with a primary key derived from that key, replaying the stored charge after comparing the payload. An unresolved outcome remains PENDING. A matching retry uses the same provider key. S04 is intentionally unsafe; retrying can duplicate effects.

Start the database as documented, then in separate terminals, from the lab root:

```bash
cd payment-provider
LAB_FAULTS_ENABLED=true ./mvnw spring-boot:run
```

```bash
cd payment-api
LAB_PAYMENT_STRATEGY=external-unprotected LAB_FAULTS_ENABLED=true ./mvnw spring-boot:run
```

Use a fresh key for each experiment and select `external-protected` for the S05 comparison. The test-only header `X-Lab-Fault` is disabled by default and intended only for loopback lab processes:

| Fault | Behavior |
| --- | --- |
| before-provider-charge | Provider returns a 503 before the effect. |
| after-provider-charge | Provider persists the charge then delays its response beyond the API's two-second timeout. |
| before-local-confirmation | API has received a provider receipt but injects a 503 before persisting the local confirmation. This simulates the interruption boundary, not an actual JVM crash. |
| after-local-commit | API delays response after a successful strategy result so a client configured with a shorter timeout loses its response. |

Send the fault on the first request only, then retry with the same key and payload and without the fault header. GitHub Actions starts the provider as a separate JVM; the API integration tests inspect both ledgers using consistent reads. E06–E07 and the E08 interruption boundary compare S04 and S05. To execute distributed integration tests manually with the provider running, set both `RUN_DYNAMODB_LOCAL_TESTS=true` and `RUN_DISTRIBUTED_TESTS=true` before `./mvnw clean verify` in payment-api. Actual process-crash/restart and the complete reproducible experiment matrix are exercised by the [formal experiment runner](experiments/README.md). Integration tests still use the injected 503 for the interruption boundary.

## Formal experiment runner

See [experiments/README.md](experiments/README.md) for the 51-case local run, deterministic race and real API process restart. CI uploads the raw evidence and summary as an artifact.

## Results, costs and cleanup

[Local results: 51/51 cases matched the hypotheses on December 27, 2026](experiments/evidence/local-2026-12-27/README.md). GitHub Actions runs the context smoke test and local HTTP/DynamoDB integration tests on Java 25 using the dedicated Compose service. No real payment data, real AWS credentials or managed AWS resources are involved. For local cleanup, stop the API and run `docker compose down -v` from the lab root. DynamoDB Local runs in memory; stopping the database discards the lab data. A separate [managed DynamoDB cross-check](experiments/managed-aws.md) covers E03, E07 and E08 in 18 cases with disposable tables, explicit account verification and cleanup. [Managed results: 18/18 matched; all four temporary tables deleted](experiments/evidence/aws-2026-12-28/README.md). The combined primary evidence is 69 cases. The managed run used two separate local JVMs and the managed database in us-east-1, not an EC2 deployment. Production authentication and tenant isolation are outside the experiment; the final strategy will not claim universal exactly-once delivery.

## References

- [Amazon Builders' Library — Making retries safe with idempotent APIs](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/)
- [Amazon DynamoDB transactions](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/transaction-apis.html)
