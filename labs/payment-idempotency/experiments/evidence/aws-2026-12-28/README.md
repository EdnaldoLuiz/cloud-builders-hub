# Managed DynamoDB cross-check — 2026-12-28 UTC

Run directory: `aws-20261228T012926Z` (December 27 in Recife). Region: `us-east-1`. The author executed the managed runner on his workstation after pulling `33d37d12021220e4439af07ac3f580496cd7d6b9`, using a dedicated temporary role. Both API and simulated provider remained separate loopback JVMs; only the backing database was managed Amazon DynamoDB.

Evidence provenance: the author supplied the complete printed 18-case run, the CSV summary, and the deletion manifest. The versioned [summary.csv](summary.csv) and [managed-tables.json](managed-tables.json) preserve those observed outputs. They are not a reconstruction of per-request JSON; the original `results.json` remains in the run directory until archived.

## Results

| Scenario | Unprotected strategy | Protected strategy |
| --- | ---: | ---: |
| E03 concurrent same key (S02 / S03) | 2 | 1 |
| E07 provider commits, response times out (S04 / S05) | 2 | 1 |
| E08 actual API kill/restart before local confirmation (S04 / S05) | 2 | 1 |

Every combination was repeated three times. Counts are local effective charges in E03, provider effective charges in E07/E08. The 12 external cases each finished with one local API confirmation and two provider HTTP calls. The runner reported `Verified 18 controlled cases; all matched expected outcomes.`

- 18/18 cases (six combinations × three repetitions), 36 payment API attempts.
- 24 provider calls, six actual API process kills/restarts, nine cases with one duplicate effect.
- The same effective-charge outcomes as the corresponding [local cases](../local-2026-12-27/README.md).

The manifest reports the expected account was verified and all four uniquely named on-demand tables are `deleted`; the runner waits for table absence before writing this state. No EC2, VPC, IAM resources created by the runner, real payment provider, or real funds. The author separately provisioned the dedicated IAM role for this lab. The manifest covers the four tables, not IAM cleanup or the wider account.

This is a functional cross-check (not a latency or throughput benchmark, not a multi-host deployment, and not a production reliability guarantee). It does not cover E01, E02, E04, E05 or E06 in the managed service. The complete local matrix plus this selected cross-check totals 69 cases and 138 payment API attempts, without counting the subsequent local regression again.
