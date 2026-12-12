# Experiment plan

Status: Formal local measurements verified; managed AWS validation pending.

## Hypotheses

- H01: Separate read/check/write operations can oversell under a controlled concurrent interleaving.
- H02: A shared synchronized method can prevent overselling within one JVM when every purchase uses the same lock.
- H03: Independent JVM locks cannot guarantee consistency across instances accessing the same inventory.
- H04: A conditional atomic stock decrement prevents overselling, but a failed subsequent order write can leave stock reduced without a new order.
- H05: A conditional DynamoDB transaction preserves stock and order atomicity across instances, including when the order operation is rejected. Transient technical failures must be counted separately.

## Scenarios

| Scenario | Initial stock | Purchase attempts | Instances | Purpose |
| --- | ---: | ---: | ---: | --- |
| A — Last unit | 1 | 2 | 1 or 2 | Expose and fix overselling. |
| B — Black Friday contention | 10 | 100 | 2 | Verify the final strategy under greater contention. |
| C — Interrupted purchase | 1 | 1 | 1 | Reject order creation and verify stock consistency. |

## Planned test matrix

The storefront includes four products, but the planned scenarios target only headphone-001 in a dedicated dataset. Other catalog products are outside the experiment and must not affect order counts or consistency checks. The following values are hypotheses, NOT measurements. Orders means new persisted orders for the tested product. Expected successful runs assume no unresolved technical failure; the naive and distributed-lock failure cases require the relevant interleaving.

| Experiment | Strategy | Scenario / instances | Expected final stock | Expected new orders |
| --- | --- | --- | ---: | ---: |
| EXP01 | naive | A / 1 | 0 | 2 |
| EXP02 | local-lock | A / 1 | 0 | 1 |
| EXP03 | local-lock | A / 2 | 0 | 2 |
| EXP04a | conditional | A / 2 | 0 | 1 |
| EXP04b | conditional | C / 1 | 0 | 0 |
| EXP05a | transactional | A / 2 | 0 | 1 |
| EXP05b | transactional | B / 2 | 0 | 10 |
| EXP05c | transactional | C / 1 | 1 | 0 |

## Controlled reproduction

The implemented Java HTTP runner uses virtual threads and a start gate. For EXP01/EXP03, the test-only repository fixture pauses immediately before the absolute stock write and a loopback TCP barrier verifies both arrivals before release. EXP03 uses two distinct child JVMs. EXP02 uses no barrier inside the synchronized method. A simultaneous client start alone does not prove the read interleaving. The instrumentation is not included in the normal application JAR.

For scenario C, seed a conflicting order ID and force the next attempted order to use that ID through a test fixture. Use a conditional order Put in both strategies. Verify the pre-existing order is unchanged and count only new orders relative to the starting snapshot. This causes a real conditional rejection, not a simulated successful transaction or an artificial post-commit exception.

## Metrics and acceptance criteria

For each run record initial stock, final stock, attempted purchases, successful responses, out-of-stock rejections, technical failures, newly persisted orders and overselling (new orders beyond initial stock). Compare response outcomes with persisted records; a lost response may not mean a failed write.

Three plain-language checks:

1. Did stock remain nonnegative?
2. Did we avoid selling more units than initially available?
3. Do remaining units plus new orders equal initial stock?

All three should hold for the transactional strategy. For scenario B, expect ten new orders, zero remaining stock and ninety out-of-stock responses if all requests resolve normally. Record technical failures independently; do not silently count them as inventory rejections. Deliberately failing strategies should demonstrate a violated invariant, not be described as successful fixes.

Total elapsed time may be recorded as contextual information, not a performance ranking. No throughput or latency percentile benchmark.

## Execution and evidence

1. Prepare a clean dedicated dataset and capture initial stock and order IDs.
2. Configure database environment, strategy and number of instances.
3. Run the workload and wait for all operations to settle; use explicit timeouts.
4. Inspect HTTP outcomes and persisted data with consistent reads; count new orders, including all Scan pages.
5. Record observations and limitations. Reset before the next run.

Start with three independent repetitions per scenario where applicable. Run locally first, then validate relevant scenarios on managed AWS. Keep local and AWS results separate, and do not infer service behavior or performance from an emulator alone.

Record test date/time zone, code commit, runtime/SDK/database versions, configuration, instance count, workload, repetition, actual errors, and deviations. Store sanitized CSV evidence under results/local or results/aws, and selected application/console screenshots and diagrams. Do not publish account identifiers, credentials, private data or confidential materials. Exact local commands are in the [reproduction guide](../docs/reproduction.md); see [results organization](results/README.md). Managed cost estimates and cleanup verification remain pending.

Local-lock implementation (V2/V3) is available as a synchronized singleton method selected at startup. Six regression tests passed, including simultaneous caller starts outside the monitor, checking persisted orders and stock in one JVM. The README documents two independent JVMs on ports 8080/8081 sharing DynamoDB Local. Both local endpoints (8080 and 8081) returned the local-lock strategy in maintainer-supplied terminal evidence. Regression tests and startup checks are not EXP02/EXP03 measurements; deterministic cross-JVM coordination was later validated in smoke runs; formal runs remain pending.

Conditional strategy (V4) is implemented using an atomic condition/decrement followed by a separate conditional order PutItem. A regression test forces a duplicate order ID via the OrderFactory fixture and checks that the existing order is unchanged while the inventory has decreased without a new order. Two independent strategy objects exercise shared database contention in one JVM; this does not substitute for formal cross-JVM EXP04a. All ten new tests passed in maintainer-supplied Surefire reports (47 total, zero failures/errors/skips). The duplicate-order rejection regression test confirmed the expected inventory inconsistency in DynamoDB Local; this is not a formal EXP04b run record. The non-idempotent decrement can be repeated by SDK retries after ambiguous failures, so technical failures remain distinct from stock rejections.

Transactional strategy (V5) is implemented with one conditional decrement and one conditional order Put in a single TransactWriteItems request. Its regression tests reuse the V4 collision fixture with the reversed inventory expectation (stock remains one, existing order unchanged, no new order). All seven transactional integration tests and seven mock-client tests passed in maintainer-supplied Surefire reports (63 total, zero failures/errors/skips). The real duplicate-ID rejection preserved stock at one and the original order, with no new order. Mock-client tests exercise request/token reuse, bounded transient retries and error classification; these are not service measurements. The standalone local endpoint also returned the transactional default. Formal scenario A/B/C executions and managed AWS validation remain pending.

Local data preparation (step 5.10.1) is implemented with the experiment-data Compose tool. It resets only headphone-001 and its own orders, requires explicit confirmation and stopped writers, verifies the prepared state, and supports A (1/0), B (10/0) and C (1/one baseline collision order). The reserved collision ID is experiment-collision-headphone-001. The existing order is excluded from new-order counts. See the lab README for commands. Maintainer terminal output verified inspect and A/B/C/A preparation, including the exact collision fixture and its removal. The subsequent Maven regression completed with BUILD SUCCESS (63 tests, zero failures/errors/skips, 7.843 s, 2026-12-10T21:02:18-03:00). A separate before/after preservation check for unrelated orders has not been supplied. Workload/coordination/evidence tools and formal measurements remain pending.

Concurrent HTTP workload tooling (step 5.10.2) is implemented in test sources. It preflights one or two loopback servers, releases up to 100 virtual-thread callers at a start gate, distributes requests round-robin and distinguishes confirmed orders, explicit stock rejections and technical failures. Manual execution requires explicit confirmation and is not discovered by the default regression suite. Eight tests use temporary HTTP servers or response classification, not real inventory measurements. All eight runner tests passed (71 automated tests total, zero failures/errors/skips). The separate manual run passed with BUILD SUCCESS and reported two transactional attempts across ports 8080/8081 (1 confirmed, 1 explicit stock rejection, 0 technical failures); database inspection showed stock 0 and one persisted order matching the HTTP 201 ID. The expected scenario A baseline was not independently captured immediately before this smoke run in the supplied evidence. This is not a formal EXP05a repetition. Deterministic read interleaving, collision injection and persisted-state evidence collection remain pending. See the lab README for commands.

Controlled reproduction tooling (step 5.10.3) starts real Spring child JVMs on the test classpath. A primary repository fixture pauses immediately before the real absolute stock write in EXP01/EXP03, after unmodified strategies read and check stock. A loopback TCP barrier verifies two expected arrivals and stock one before releasing either write. EXP02 must not use this barrier. A primary OrderFactory fixture forces real duplicate-ID rejection in EXP04b/EXP05c; the harness verifies HTTP, SDK logs and persisted state, including the unchanged baseline order. No production JAR changes. All five new automated tests passed (76 total, BUILD SUCCESS). The four controlled smoke runs also passed: EXP01 and EXP03 each persisted two confirmed orders from initial stock one, with both reads observed at the barrier; EXP04b rejected the duplicate order but left stock zero; EXP05c rejected the same duplicate and preserved stock one. Both collision runs preserved the original order and returned the expected HTTP 500. See the lab README for actual run timestamps, process IDs, outcomes and order IDs. Raw child logs were not independently supplied. The remaining matrix plans and structured evidence were subsequently exercised in the full smoke batch; formal repetitions and managed measurements remain pending.

Structured evidence tooling (step 5.10.4) extends the same child-JVM harness to all eight plans; four run without instrumentation. The local matrix script executes each plan once for smoke validation or three times for formal execution, after explicit confirmation and a clean checkout. Every complete observation records summary, individual attempts, before/after orders and barrier arrivals as CSV. Batch metadata and per-run status/logs are retained in ignored target output. Divergent observations are recorded before verification fails and halt the matrix; incomplete runs are not fabricated. The eight-plan smoke batch completed with all eight expected outcomes verified and aggregate CSV printed (112 attempts: 17 confirmed, 93 stock rejections, 2 expected technical failures, zero unexpected technical failures). EXP05b persisted ten matching orders from 100 attempts and preserved all invariants. See the lab README for observed results and evidence limitations. Maintainer-supplied Surefire reports confirm 81 automated tests (76 previous + 5 ExperimentEvidenceTests), zero failures, errors or skips. The separate ControlledInterleavingRun report is the last manual execution and is excluded from the automated count. The automated build's final Maven status line was not supplied; all eight manual matrix builds reported BUILD SUCCESS. Formal results will be reviewed and copied to results/local separately; managed AWS measurements remain pending.

Local closure (step 5.10.5): a read-only Python standard-library auditor independently reconciles the eight-plan or 24-run matrix CSVs with baseline/final orders, HTTP outcomes, per-port assignment, barrier arrivals, selected log markers, invariants and metadata. Seven synthetic tests cover valid and corrupted evidence. Maintainer terminal output confirms seven Python audit tests passed in 0.029 s (OK) and the existing smoke batch `smoke-20261211T014741Z-fsFAWG` returned `EVIDENCE_VERIFIED phase=smoke runs=8 attempts=112 confirmed=17 out_of_stock=93 technical_failures=2`. The batch was copied outside target to a local backup directory; the copy command reported no error. The audit ran against existing files without repeating purchases. Combined with the prior 81 Java test reports, this establishes 88 passing automated tests across the two suites (not one combined build). Raw files were audited in the maintainer's environment, not independently transferred for review. No formal or managed AWS measurements are claimed.

## Formal local results (steps 6.1–6.2)

Formal local batch `formal-20261212T125716Z-3fQwq4` completed on 2026-12-12 at tested commit `a55298707fac9987a63c4efc6b0e1c23bd7fd2d5`: 24 runs, 336 attempts, 51 confirmations matching new persisted orders, 279 explicit stock rejections, six intentional technical failures, zero unexpected technical failures. All 24 outcomes matched the hypotheses; all final stock values were nonnegative, 18/24 runs avoided overselling and 15/24 preserved inventory balance. All nine transactional runs preserved every invariant. The maintainer's independent auditor passed; the full archive was separately reconciled with the CSVs and selected logs. Public consolidated CSVs preserve all recorded rows; raw logs are excluded. Managed AWS validation remains pending.

See [formal local evidence and analysis](results/local/formal/formal-20261212T125716Z-3fQwq4/README.md). Earlier paragraphs describe historical milestones and pending work at those milestones.

## Managed AWS validation plan (approved scope)

See the [AWS infrastructure and lifecycle plan](../infrastructure/README.md). Keep managed DynamoDB observations with local JVMs separate from demonstrations on two EC2 hosts. Preserve unexpected outcomes, including transaction contention, rather than requiring the emulator's exact HTTP counts. The existing local evidence is immutable. No managed resources or measurements exist yet.
