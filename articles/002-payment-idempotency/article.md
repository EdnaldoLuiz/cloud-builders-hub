# One Click. Two Charges. What Went Wrong?

A payment request timed out. The client sent the same request again. We tested five strategies across 69 controlled cases using DynamoDB Local and Amazon DynamoDB to find out what really happened.

---

Imagine paying $49.90 for an order. You click **Pay** once, but the request times out. The application cannot tell whether the payment succeeded, so the client retries.

Eventually, the checkout receives a confirmation.

But the payment provider has recorded two charges: $99.80 for a single $49.90 payment intent.

How could that happen if the application already had an idempotency key and ultimately recorded only one successful payment?

That is the question behind the second experiment in *Beyond the Happy Path*.

The story is fictional. The results below come from an experimental application I built using Java, Spring Boot, DynamoDB Local, and Amazon DynamoDB. No real payments were processed.

## 1. What should happen when a payment is retried?

Before choosing any implementation, I defined what the application must preserve:

- A single payment intent must not create more than one effective charge.
- Two independent payment intents must be allowed, even if their amounts are identical.
- Reusing an intent's identifier with a different payload must be rejected.
- An unresolved outcome should be recoverable when the provider becomes available, without duplicating the original effect.

The important distinction is between an **attempt** and an **intent**.

A client may submit two HTTP requests because it did not receive a response, but both requests can represent the same intended payment.

The opposite is also true: two purchases of $49.90 may represent two perfectly legitimate intentions.

For this reason, the client supplies a stable `Idempotency-Key`:

```http
POST /api/payments
Idempotency-Key: payment-123
Content-Type: application/json

{"amountMinor":4990,"currency":"USD"}
```

The client generates the key for a new payment intent and keeps it unchanged when retrying that intent. The identity-aware implementations store a canonical fingerprint of the currency and amount to detect incompatible reuse. It does not use the amount itself as the identity.

This distinction is also discussed in [Making retries safe with idempotent APIs](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/) in the Amazon Builders' Library.

## 2. Starting simple: three local strategies

The initial application was deliberately small. It had a payment API and two DynamoDB tables: one for payment intents and another for simulated charge records.

At this stage, the charge record itself is the simulated financial effect. There is no external provider.

### Strategy 1 — Process every request

The naive implementation creates a new charge whenever the endpoint receives a valid request. The idempotency key is present, but no mechanism enforces its uniqueness as a payment intent.

Two requests with the same key produce two charge records.

Even a timeout after the first write does not prevent the second request from creating another charge. A missing response says nothing definitive about whether the first write happened.

### Strategy 2 — Check before charging

The next implementation reads the intent first. If it already exists, the API returns the original receipt. Otherwise, it creates a charge and saves the intent.

This works for sequential retries. But what if two requests arrive concurrently?

Both callers can read the missing key before either has written it. Neither read prevents the other caller from proceeding.

I even enabled strongly consistent reads in the lookup. According to the [DynamoDB read consistency documentation](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/HowItWorks.ReadConsistency.html), read-committed isolation does not stop an item from changing immediately after it has been read.

The problem is not a stale read. It is the gap between reading and acting.

### Strategy 3 — Make the identity and charge atomic

Instead of recording the intent and effect separately, I used DynamoDB's `TransactWriteItems` to perform both writes together.

In simplified pseudocode:

```text
TRANSACTION:
    PUT intent(key, fingerprint, chargeId)
        IF intent key does not exist

    PUT charge(chargeId, amount, currency)
        IF charge ID does not exist
```

The transaction either creates both records or creates neither. The conditional intent write determines which concurrent caller wins. The other caller resolves the recorded intent and returns the original charge when the payload matches.

DynamoDB [supports atomic writes across tables in the same account and Region](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/transaction-apis.html). The application keeps its own persisted business identity; it does not rely solely on the DynamoDB transaction request token, which has a [limited idempotency window](https://docs.aws.amazon.com/amazondynamodb/latest/APIReference/API_TransactWriteItems.html).

![Figure 1. Two concurrent callers see the same missing key. Check-then-act creates two effective charges; the atomic transaction allows one charge and replays the receipt for the other caller.](figures/local-race.png)

*Figure 1 — Illustrative concurrent interleaving. The observed effective-charge counts were two and one, respectively, in all three E03 repetitions of S02 and S03.*

Here is what the experiments showed.

| Scenario | Naive | Check then act | Atomic |
| --- | ---: | ---: | ---: |
| Same key, sequential requests | 2 | 1 | 1 |
| Timeout after local commit, then retry | 2 | 1 | 1 |
| Same key, concurrent requests | 2 | 2 | 1 |
| Same key, changed amount | — | — | 1 (HTTP 422 on retry) |
| Different keys, identical amount | — | — | 2 |

*Numbers represent effective simulated charges per case. Each tested combination was repeated three times. A dash means that combination was not included in the formal matrix.*

The last row is important. Two charges are correct when there are two distinct payment intents. Idempotency is not a general rule that all equal-looking requests must be merged into one.

For the local charge model, the atomic strategy preserved the invariants in every case we tested.

But what happens when the effect belongs to another service?

## 3. Moving the charge beyond the transaction boundary

To investigate that question, I introduced an independent simulated payment provider.

```text
Client ──HTTP──> Payment API ──HTTP──> Payment provider
                     │                       │
                     ▼                       ▼
                Local records          Provider ledger
```

Both applications run in separate Java Virtual Machines (JVMs), with separate tables in the same DynamoDB Local instance. Their records are deliberately independent: the API cannot include the provider's HTTP operation in its local database transaction.

The provider's ledger is now the authoritative source of effective charges. The API's local records represent the application's knowledge of those charges.

That changes what we need to measure.

### Strategy 4 — Protect the local workflow

The API first conditionally creates a durable `PENDING` payment intent. It calls the provider and, after receiving a successful response, atomically writes the local receipt and changes the intent to `SUCCEEDED`.

This protects the local identity and confirmation. However, the provider does not receive a stable idempotency key. Every successfully processed provider request creates a new effective charge.

Now consider what happens when the provider records a charge but its response does not arrive before the API's timeout:

1. The API persists the pending intent.
2. The provider records charge A.
3. The API times out without receiving the receipt.
4. The client retries with the original intent key.
5. The API finds the pending intent and calls the provider again.
6. The provider records charge B. The API receives the response and stores one local confirmation.

A timeout is an **unknown outcome**, not proof of failure.

The API has one successful local record. The provider has two effective charges. Protecting the application's transaction was necessary, but it was not sufficient.

There is another way to create the same uncertainty: the provider returns a successful receipt, but the API process stops before saving its local confirmation.

In the lab, I tested that boundary by killing the API JVM after it received the provider's receipt. The database and provider remained running. I verified that the pending intent still existed, restarted the API, and retried using the original key.

The unprotected provider created another charge.

### Strategy 5 — Preserve the same identity at the provider

The final implementation persists a separate, stable provider key together with the pending intent **before** making the first remote call.

Whenever the intent is still pending and a remote retry is needed, the API uses that same provider key, including after a process restart.

The provider derives its charge identifier from the supplied key and uses a conditional DynamoDB write. If that charge already exists, it validates the original payload and returns the existing receipt rather than inserting another charge.

The API then completes its local transaction.

In simplified pseudocode:

```text
intent = claim_or_load(client_key, fingerprint, provider_key)

if intent is SUCCEEDED:
    return saved_receipt

receipt = provider.charge(payload, intent.provider_key)

TRANSACTION:
    save receipt
    change intent from PENDING to SUCCEEDED
```

The HTTP call still is not part of a distributed database transaction. The difference is that the side effect itself is now protected by a stable identity at the service responsible for creating it.

If the API loses the response or restarts before persisting the receipt, it can repeat the remote request without creating a new charge under the simulated provider's contract.

## 4. What actually happened?

I compared the two external strategies with three fault scenarios.

![Figure 2. After a provider charge with no local confirmation, a retry without provider idempotency creates a second charge; a retry with the persisted provider key returns the first charge. Both strategies end with one API confirmation.](figures/external-recovery.png)

*Figure 2 — The E07/E08 recovery boundary and final ledger counts, reproduced in all three repetitions per strategy and scenario.*

| Injected failure | S04: API confirmations / provider charges | S05: API confirmations / provider charges |
| --- | ---: | ---: |
| Before the provider charges | 1 / 1 | 1 / 1 |
| After the provider charges, response times out | **1 / 2** | 1 / 1 |
| API process killed before local confirmation | **1 / 2** | 1 / 1 |

*The table shows the final counts after retry, not the intermediate state. All three repetitions of each combination had the displayed outcome.*

Both strategies made two HTTP calls to the provider in every case. The difference was the number of effective charges, not the number of network attempts.

Notice another detail: in both the pre-charge failure (E06) and the post-charge timeout (E07), the API returned HTTP 503 on the first attempt and HTTP 201 on the retry. Yet the unprotected provider produced one charge in the first scenario and two in the second. In E08, the first request ended without an HTTP response because the API process was killed; the retry returned HTTP 201.

The same outward error can hide different committed effects. The API status alone does not tell us whether it is safe to repeat an unprotected provider operation.

That is the most revealing result of this investigation.

**The local database reported one completed payment in both strategies. Only the provider ledger revealed the duplicate charge.**

## 5. How the experiment was measured

The lab used Spring Boot 4.0.10, Java 25, and a Python experiment runner. I first ran the complete matrix on GitHub Actions with DynamoDB Local 3.3.1.

Across the five strategies, eight scenarios formed 17 applicable combinations. Each combination was run three times with fresh intent keys:

- 51 controlled experiment cases; 102 payment API attempts.
- 36 HTTP calls to the separate provider across the external cases.
- Six real API process kills and restarts.
- 18 cases with one duplicate effect each, all in deliberately unsafe strategies.

Rather than just count successful HTTP responses, the runner independently read the persisted charge records and local confirmations after each case. Concurrency was deliberately synchronized at the lookup boundary. Timeouts were induced by delayed responses after persistence. The process-kill scenario was executed with the actual API process, not only a simulated error code.

All 51 cases matched the hypotheses. That includes the intentionally incorrect behavior we expected to reproduce.

The [verified summary and reproduction links](https://github.com/EdnaldoLuiz/cloud-builders-hub/tree/1bd5a2a9477b4fada7a6b4dd920be0d422fc779c/labs/payment-idempotency/experiments/evidence/local-2026-12-27) are available in the repository, together with the [original GitHub Actions run and evidence artifact](https://github.com/EdnaldoLuiz/cloud-builders-hub/actions/runs/52171162344).

### Cross-checking on Amazon DynamoDB

I then switched the database to managed Amazon DynamoDB in `us-east-1` and repeated three decisive scenarios: E03 (concurrency, S02/S03), E07 (provider timeout, S04/S05), and E08 (API crash, S04/S05). The API and simulated provider still ran as two independent local JVMs; I did not deploy them to EC2.

The results were identical to the corresponding local cases: two effective charges with the unsafe strategy, one with the protected strategy, in all three repetitions of each comparison. Both external strategies again ended with one local confirmation.

| Environment | Controlled cases | Payment API attempts | Provider calls | Duplicate-effect cases |
| --- | ---: | ---: | ---: | ---: |
| DynamoDB Local | 51 | 102 | 36 | 18 |
| Amazon DynamoDB (selected scenarios) | 18 | 36 | 24 | 9 |
| **Total** | **69** | **138** | **60** | **27** |

All 69 cases matched the predefined hypotheses, including 12 actual API process kills and restarts. The four temporary on-demand tables were removed after the managed run. Its [recorded results and deletion manifest](https://github.com/EdnaldoLuiz/cloud-builders-hub/tree/main/labs/payment-idempotency/experiments/evidence/aws-2026-12-28) are available in the repository.

### What this does not prove

These are controlled functional experiments, not a load test or an estimate of the probability of a duplicate charge in production.

DynamoDB Local is a development and testing tool, and the [AWS documentation describes differences from the managed service](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/DynamoDBLocal.UsageNotes.html), including transaction conflict behavior. The managed cross-check corroborates the selected outcomes, but it is not a repetition of the full matrix or a test of production-scale contention.

The simulated provider also has a specific contract: it retains the key, checks payload compatibility, and atomically records the effect. A real provider may have different retention periods, scopes, and recovery APIs. Losing or expiring the identity, reusing it incorrectly, or calling a provider without such guarantees changes the problem.

The lab has one identity scope, no expiration policy, no real payment processing, and no autonomous reconciliation worker. In production, the key should be scoped to the caller and operation, with documented retention and payload rules. If a provider cannot deduplicate a retry, an ambiguous outcome requires reconciliation using its supported status or lookup mechanisms rather than blindly charging again. The lab does not promise universal exactly-once delivery or successful recovery if the provider never becomes available.

## 6. The takeaway

Idempotency is not simply adding a header to a request, nor is it simply checking whether a row exists.

It is a contract about an intended effect, and that contract has to hold where the effect is created.

DynamoDB transactions protected the local charge and intent when both belonged to the same transactional boundary. Once the charge moved into another service, the application needed a durable identity that could survive uncertain outcomes and be enforced by the provider.

Before deciding that a retry is safe, I would ask:

- Does the retry express the original intent?
- Can concurrent callers duplicate the effect?
- Which service owns the authoritative record of that effect?
- What happens if that service succeeds but the caller never learns about it?

The next time an API times out, ask yourself whether the operation failed or whether you simply failed to receive its result.

Those are two very different problems.

---

**Explore the lab:** [Payment Idempotency Lab — Cloud Builders Hub](https://github.com/EdnaldoLuiz/cloud-builders-hub/tree/main/labs/payment-idempotency)

**Further reading:** [AWS Well-Architected — Make mutating operations idempotent](https://docs.aws.amazon.com/wellarchitected/latest/framework/rel04-bp04.html).
