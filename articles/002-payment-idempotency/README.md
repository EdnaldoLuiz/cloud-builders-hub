# Article 002 — Payment Idempotency

Status: reviewed local-evidence publication candidate; not submitted or published. Local experimental evidence is verified; the optional managed DynamoDB cross-check has not been executed.

Working title: *One Click. Two Charges. What Went Wrong?*

Series: *Beyond the Happy Path*.

## Reader promise

Understand why a missing response is not a failed operation, why checking for an idempotency key does not make a write atomic, and why local correctness is not enough when an independent provider owns the financial effect.

## Materials

- [Reviewed English article](article.md)
- [Publication handoff and evidence audit](publication.md)
- [Cover illustration](figures/cover.webp) — fictional checkout, not an application screenshot
- [Figure 1 — Local concurrency](figures/local-race.png)
- [Figure 2 — External recovery](figures/external-recovery.png)
- [Lab](../../labs/payment-idempotency/README.md)
- [Verified local evidence](../../labs/payment-idempotency/experiments/evidence/local-2026-12-27/README.md)
- [Formal runner](../../labs/payment-idempotency/experiments/README.md)
- [Optional managed DynamoDB cross-check](../../labs/payment-idempotency/experiments/managed-aws.md)

## Editorial decisions

- Tell one fictional checkout story; develop it from local retries and concurrent requests to the remote transaction boundary.
- Keep the local and external result tables separate because the authoritative ledger changes.
- Prefer two compact diagrams: the local check-then-act race and the external timeout/retry comparison. The original diagrams are placed in the draft at their corresponding evidence; both are schematic explanations, not screenshots or raw traces.
- Distinguish intentional unsafe observations from failed experiment assertions. Do not add the post-change regression run to the primary experiment count; it is a repeat of the same matrix.
- No raw evidence is reconstructed: the versioned CSV is the aggregate from the actual CI log, and the original artifact contains raw JSON while retained.
- If the optional managed test is executed, add a short, separately labeled results paragraph/table with the actual counts and link. Do not state that it happened until evidence and teardown are verified. The local-only draft is coherent and can be reviewed now.
- Do not imply a full production payment system, real provider, multi-host deployment, universal exactly-once delivery, or production failure rate.

## Visual assets

Use the cover as the publication header image, not as evidence of a working checkout UI. The two diagrams are generated from [the editable Pillow source](figures/render.py); run it in the figures directory with Python 3 and Pillow installed. It uses Inter if available (set `INTER_FONT_DIR` to the directory containing the Inter regular and bold TTF files) and otherwise falls back to DejaVu Sans. The figures reproduce the verified aggregate outcomes; the flow arrows describe an illustrative interleaving, not an exact recorded event trace. The cover is an original AI-generated editorial illustration, optimized as WebP. No AWS or payment-brand marks are used.

## Before publishing

- [x] Technical/editorial pass against the original CI evidence.
- [ ] Final author review of English text, title and subtitle.
- [ ] Decide whether to wait for managed DynamoDB evidence.
- [x] Generate and inspect original article illustrations and cover.
- [ ] Author approval of cover and figures; upload them individually to Builder Center if needed.
- [ ] Check all links and edit Markdown as needed for AWS Builder Center; do not assume platform support for code blocks or diagram rendering.
- [x] Check experimental claims, limitations and counts against the local evidence.
- [ ] If the managed cross-check is executed, verify its results and cleanup before changing any claims.
- [ ] Record publication URL and date after author publishes.

The draft is not an official AWS statement. Do not include private program information or unpublished account details.
