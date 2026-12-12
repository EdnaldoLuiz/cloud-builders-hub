# Experiment results

Status: In progress — formal local observations verified; managed AWS observations pending.

The owning lab stores sanitized evidence here; articles should link to the relevant commit and dataset, not duplicate raw records.

| Location | Purpose |
| --- | --- |
| local/smoke/ | Reviewed preliminary observations, if retained for publication |
| local/formal/<batch-id>/ | Formal local results; one batch per independent execution |
| aws/<batch-id>/ | Managed AWS results only, with separate environment and cost/cleanup records |

Generated data initially lives in ignored target/experiment-evidence. Preserve complete raw batches outside target, including unsuccessful or partial runs, before cleaning. Run the independent auditor against the original batch before sanitizing or copying it. Publish only reviewed CSVs and metadata; do not commit raw logs, absolute machine paths, credentials, account identifiers or personal data. Retain an audit record with the code commit, batch ID, phase, auditor version/commit and output. Document exclusions, failures, deviations and repeat attempts rather than overwriting results.

For a formal batch, retain aggregate summary.csv, per-run attempts.csv, orders.csv and barrier.csv, and sanitized environment metadata. Include a README with commands, date/time zone, actual versions, scope, limitations and the original batch status. Keep smoke and formal observations distinct. ## Available dataset

- [Formal local batch, 2026-12-12](local/formal/formal-20261212T125716Z-3fQwq4/README.md) — 24 runs, 336 attempts; independently audited. Combined CSVs retain the individual run IDs and all rows. No raw logs or machine paths are published.
