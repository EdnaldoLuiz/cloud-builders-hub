# Recorded DynamoDB Local evidence — 2026-12-27

Source: [GitHub Actions run 52171162344](https://github.com/EdnaldoLuiz/cloud-builders-hub/actions/runs/52171162344), [PR #41](https://github.com/EdnaldoLuiz/cloud-builders-hub/pull/41), tested checkout `0a8e8bdfe869cb1bc1b32296ce1b06cb8aa38f65`, experiment implementation `70d5cbe9fa063654d5a5a9fa5af15fadbd90ba7f`. The CSV is transcribed verbatim from the successful workflow's printed summary. The original workflow artifact is named `payment-idempotency-local-evidence` (ID 18000696803); it contains raw case JSON, CSV and process logs while retained by Actions. This directory preserves the verified aggregate, not a reconstruction of raw evidence.

Environment: Java 25 (Corretto), Spring Boot 4.0.10, DynamoDB Local 3.3.1, independent provider JVM and HTTP API on the GitHub-hosted runner. All 16 API tests and one provider test passed; the runner verified 51/51 cases (17 combinations × 3 independent fresh-key repetitions, 102 payment HTTP attempts, 36 provider HTTP calls). Six E08 cases verified a real process kill/restart.

## Observed effects per case

| Scenario | S01 naive | S02 check then act | S03 atomic | S04 local only | S05 provider identity |
| --- | ---: | ---: | ---: | ---: | ---: |
| E01 sequential duplicate | 2 | 1 | 1 | — | — |
| E02 lost response after local commit | 2 | 1 | 1 | — | — |
| E03 concurrent same key | 2 | 2 | 1 | — | — |
| E04 incompatible payload | — | — | 1 (422 on retry) | — | — |
| E05 independent equal payloads | — | — | 2 (legitimate) | — | — |
| E06 failure before provider effect | — | — | — | 1 | 1 |
| E07 lost provider response | — | — | — | 2 | 1 |
| E08 API crash before local confirmation | — | — | — | 2 | 1 |

Each cell was observed in all three repetitions. For S04/S05, the count is the provider's authoritative simulated ledger; for S01–S03, it is the local charge ledger. Both distributed strategies had exactly one local confirmation in every case. E05 uses two distinct identities and is not a violation.

In this deliberately selected matrix, 18 cases produced one duplicate charge each: nine S01 cases, three S02 race cases, six S04 post-effect timeout/crash cases. There is no statistical claim about production duplication probabilities or latency, no real money, and no managed AWS data in this run. The strongest result is the mismatch between one local receipt and two provider effects under S04.

Managed DynamoDB cross-check: [18 additional cases verified separately](../aws-2026-12-28/README.md).
