# Publication handoff — Article 002

Status: ready for author review as a **local-only** article. Managed DynamoDB validation is optional and not yet executed. No publication action has been taken.

## Publication metadata

- **Title:** One Click. Two Charges. What Went Wrong?
- **Subtitle:** A payment request timed out. The client sent the same request again. We tested five strategies across 51 controlled cases with DynamoDB Local to find out what really happened.
- **Series:** Beyond the Happy Path
- **Suggested topic tags (confirm availability in the editor):** Amazon DynamoDB, Distributed Systems, Reliability, Backend Development, Idempotency
- **Cover:** [cover.webp](figures/cover.webp) — original AI-generated fictional editorial illustration.
- **Body:** [article.md](article.md). Title and subtitle are included for GitHub preview; enter them in the appropriate publication fields instead of duplicating them in the body.
- **Illustrations:** [Figure 1](figures/local-race.png), [Figure 2](figures/external-recovery.png). Preserve their alt text and captions when inserting them in the publication editor. These explain the experiment rather than depict captured UI or exact traces.

If the editor does not support a Markdown feature or relative images, insert the corresponding image/table/code block using the available editor controls and preview the result. Check mobile readability, links, and figure placement. The publication platform has not been opened or tested in this milestone.

## Evidence audit (2026-12-27)

Compare the [original successful CI log and artifact](https://github.com/EdnaldoLuiz/cloud-builders-hub/actions/runs/52171162344) with the [pinned versioned summary](https://github.com/EdnaldoLuiz/cloud-builders-hub/tree/1bd5a2a9477b4fada7a6b4dd920be0d422fc779c/labs/payment-idempotency/experiments/evidence/local-2026-12-27).

| Assertion | Verified |
| --- | --- |
| Applicable combinations | 17 |
| Fresh-key repetitions per combination | 3 |
| Cases checked | 51/51 |
| Payment API attempts | 102 |
| Provider HTTP calls | 36 |
| Duplicate-effect cases | 18 (each had one extra charge) |
| E08 actual API process kill/restart cases | 6 |
| External cases | 18, each with one final API confirmation |
| E06 / E07 first and retry response statuses | 503, 201 (checked by successful runner assertions) |
| E08 first request, retry status | Transport error without HTTP status, 201 |
| Original local integration tests | 17/17 |

All 17 CSV rows match the original CI log. Counts are derived from that single primary run; the successful subsequent regression is independent confirmation, not additional cases in the article's headline. Original raw JSON and logs can be retained through the Actions artifact while available; the versioned CSV is the aggregate, not fabricated raw evidence. No managed AWS results have been counted.

## Decision before submission

Two valid publication paths:

1. **Local-only:** publish the reviewed candidate as written, with explicit environment and limitations. No infrastructure changes are needed.
2. **Managed cross-check:** first execute the [prepared 18-case cross-check](../../labs/payment-idempotency/experiments/managed-aws.md) with an authorized temporary AWS role. Review actual outcomes, account/region and table teardown. Add a separately labeled managed-results paragraph/table and update the subtitle or counts only as supported. If unexpected results occur, investigate and report them honestly.

Do not publish on the author's behalf without explicit direction. Once published, record the verified URL and date in [README.md](README.md).
