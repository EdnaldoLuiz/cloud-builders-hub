# Formal local results — 2026-12-12

Status: Verified (local dataset only).

Batch: `formal-20261212T125716Z-3fQwq4`. Original batch status COMPLETE. Tested code: [a552987](https://github.com/EdnaldoLuiz/cloud-builders-hub/commit/a55298707fac9987a63c4efc6b0e1c23bd7fd2d5). Started at 12:57:16 UTC (09:57:16 UTC-03); last manual build ended at 13:02:02 UTC (10:02:02 UTC-03). Three separately reset repetitions of each of eight plans; fresh child JVMs each run. Environment details are in [environment.txt](environment.txt). The elapsed batch time includes setup and process startup; it is not a latency or throughput benchmark.

## Reproduction and audit

From the tested commit, with the local dataset dedicated to the lab and other writers stopped:

```bash
bash scripts/run-experiment-matrix.sh --confirm-reset 3
python3 -B scripts/verify_evidence.py target/experiment-evidence/formal-20261212T125716Z-3fQwq4
```

Use the actual new batch path for a reproduction. The maintainer's audit at the tested commit returned:

```text
EVIDENCE_VERIFIED phase=formal runs=24 attempts=336 confirmed=51 out_of_stock=279 technical_failures=6
```

The complete original archive was also separately reviewed: all 24 per-run summaries match the batch summary; 336 attempts match their logged HTTP outcomes and round-robin port assignments; all 51 confirmed IDs match new persisted orders and timestamps; six baseline orders remain unchanged; all 12 barrier arrivals match the expected ports and observed stock one. All 24 run logs show BUILD SUCCESS, with matching child startup markers for 36 JVM starts. Six expected duplicate-order rejections are corroborated by child SDK logs. Original logs remain in the maintainer's private backup; no raw logs, absolute local paths or account data are included here.

The public CSV files preserve all observed rows, with individual attempts, orders and barrier files concatenated in batch order (one header per CSV), and line endings normalized to LF. This public projection is not the original directory layout expected by the audit script. The original batch remains the audit input.

## Observations across three repetitions per experiment

| Experiment | Attempts | Confirmed | Stock rejections | Expected technical failures | New orders | Oversold units | Stock nonnegative | No overselling | Inventory balance |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | --- |
| EXP01 | 6 | 6 | 0 | 0 | 6 | 3 | 3/3 | 0/3 | 0/3 |
| EXP02 | 6 | 3 | 3 | 0 | 3 | 0 | 3/3 | 3/3 | 3/3 |
| EXP03 | 6 | 6 | 0 | 0 | 6 | 3 | 3/3 | 0/3 | 0/3 |
| EXP04a | 6 | 3 | 3 | 0 | 3 | 0 | 3/3 | 3/3 | 3/3 |
| EXP04b | 3 | 0 | 0 | 3 | 0 | 0 | 3/3 | 3/3 | 0/3 |
| EXP05a | 6 | 3 | 3 | 0 | 3 | 0 | 3/3 | 3/3 | 3/3 |
| EXP05b | 300 | 30 | 270 | 0 | 30 | 0 | 3/3 | 3/3 | 3/3 |
| EXP05c | 3 | 0 | 0 | 3 | 0 | 0 | 3/3 | 3/3 | 3/3 |
| Total | 336 | 51 | 279 | 6 | 51 | 6 | 24/24 | 18/24 | 15/24 |

All 24 observations match the planned outcomes; zero unexpected technical failures. Passing the hypothesis check does not mean preserving the invariants. No negative final stock was observed, even in the overselling cases.

## Interpretation

- H01: EXP01 deliberately forces two reads before either absolute write. Each run sells two units from initial stock one, leaving stock zero. This demonstrates the lost-update/overselling interleaving, not its natural frequency.
- H02/H03: EXP02 serializes callers through the same JVM monitor; EXP03 uses independent local monitors in two JVMs and reproduces overselling. This is not a shared distributed lock.
- H04: EXP04a prevents excess sales with conditional decrement. EXP04b intentionally rejects order creation after decrement; the inventory balance is violated in all three runs, without overselling. The baseline order remains unchanged.
- H05: EXP05a, EXP05b and EXP05c preserve all three invariants across nine runs. In EXP05c the rejected order creation leaves stock one and no new order, unlike EXP04b. Both collision cases report HTTP 500.
- EXP05b: 150 requests assigned to each port over three runs. Confirmations per port 8080/8081 were 9/1, 8/2 and 8/2. The allocation of successful purchases is uneven, but correctness holds. No fairness or performance conclusion is supported.

## Evidence files

- [summary.csv](summary.csv): 24 observations.
- [attempts.csv](attempts.csv): 336 attempts.
- [orders.csv](orders.csv): 63 snapshot records (51 new orders and six pre-existing orders recorded before and after).
- [barrier.csv](barrier.csv): 12 arrivals.
- [environment.txt](environment.txt): recorded runtime, versions and image identifiers.

Limitations: synthetic fixture, single tested product, fixed workloads, three repetitions, DynamoDB Local rather than managed AWS, controlled interleavings and intentionally induced duplicate IDs. No production correctness guarantee, performance ranking, natural failure probability or HTTP exactly-once semantics. Managed-service validation remains pending.
