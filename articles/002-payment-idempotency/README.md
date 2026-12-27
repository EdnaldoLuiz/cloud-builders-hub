# Article 002 — Payment Idempotency

Status: editorial draft; not submitted or published. Local experimental evidence is verified; the optional managed DynamoDB cross-check has not been executed.

Working title: *One Click. Two Charges. What Went Wrong?*

Series: *Beyond the Happy Path*.

## Reader promise

Understand why a missing response is not a failed operation, why checking for an idempotency key does not make a write atomic, and why local correctness is not enough when an independent provider owns the financial effect.

## Materials

- [English article draft](article.md)
- [Lab](../../labs/payment-idempotency/README.md)
- [Verified local evidence](../../labs/payment-idempotency/experiments/evidence/local-2026-12-27/README.md)
- [Formal runner](../../labs/payment-idempotency/experiments/README.md)
- [Optional managed DynamoDB cross-check](../../labs/payment-idempotency/experiments/managed-aws.md)

## Editorial decisions

- Tell one fictional checkout story; develop it from local retries and concurrent requests to the remote transaction boundary.
- Keep the local and external result tables separate because the authoritative ledger changes.
- Prefer two compact diagrams: the local check-then-act race and the external timeout/retry comparison. The draft currently uses editable text diagrams; create publication visuals in a later editorial pass.
- Distinguish intentional unsafe observations from failed experiment assertions. Do not add the post-change regression run to the primary experiment count; it is a repeat of the same matrix.
- No raw evidence is reconstructed: the versioned CSV is the aggregate from the actual CI log, and the original artifact contains raw JSON while retained.
- If the optional managed test is executed, add a short, separately labeled results paragraph/table with the actual counts and link. Do not state that it happened until evidence and teardown are verified. The local-only draft is coherent and can be reviewed now.
- Do not imply a full production payment system, real provider, multi-host deployment, universal exactly-once delivery, or production failure rate.

## Before publishing

- [ ] Review English draft with author, title and subtitle.
- [ ] Decide whether to wait for managed DynamoDB evidence.
- [ ] Generate and review original article illustrations and cover.
- [ ] Check all links and edit Markdown as needed for AWS Builder Center; do not assume platform support for code blocks or diagram rendering.
- [ ] Review final statements, limits and evidence before submission.
- [ ] Record publication URL and date after author publishes.

The draft is not an official AWS statement. Do not include private program information or unpublished account details.
