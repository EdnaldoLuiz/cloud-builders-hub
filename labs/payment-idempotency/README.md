# Payment Idempotency Lab

Status: In progress — bootstrap only. Business logic, experiments and managed-AWS validation are pending.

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

Faults will be injected only in the isolated lab. We will compare persisted effects independently of HTTP status, and capture requests, provider attempts, charge identifiers, recovery outcomes and invariant violations. All expectations above are hypotheses, not measured results. The detailed runner and actual evidence will be introduced in subsequent milestones.

## Bootstrap setup

Prerequisites: a Java 25 JDK (Amazon Corretto or equivalent) and access to Maven Central for the initial build. Versions are pinned to the existing Black Friday lab's validated stack: Spring Boot 4.0.10, AWS SDK BOM 2.59.16, Maven 3.9.11 via the Apache Maven Wrapper 3.3.4 (only-script; license and notice included).

From the repository root:

```bash
cd labs/payment-idempotency/payment-api
java -version
./mvnw clean verify
./mvnw spring-boot:run
```

On Windows, use `mvnw.cmd`. Expected bootstrap behavior: the Spring context smoke test passes, an executable JAR is generated under `target/`, and the application can start. No payment routes or database configuration exist yet. Stop the application with Ctrl+C.

## Results, costs and limitations

No business experiment has been executed yet. The bootstrap has no AWS credentials, cloud infrastructure or billable AWS resources. Future managed-AWS runs will have separate setup, permissions, cost and teardown instructions. Emulator results will be distinguished from managed-service results. Production requirements such as authentication, tenant isolation and permanent business uniqueness are outside this lab. The final strategy will not claim universal exactly-once delivery.

## References

- [Amazon Builders' Library — Making retries safe with idempotent APIs](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/)
- [Amazon DynamoDB transactions](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/transaction-apis.html)
