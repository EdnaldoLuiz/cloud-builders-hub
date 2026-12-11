#!/usr/bin/env python3
"""Read-only audit of a completed local matrix batch. No database access."""
import argparse
import csv
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

# Independent statement of the planned hypotheses, not a copy of measured results.
# strategy, fixture, instances, initial stock, attempts, final stock, new orders
PLANS = {
    "EXP01": ("naive", "barrier", 1, 1, 2, 0, 2),
    "EXP02": ("local-lock", "none", 1, 1, 2, 0, 1),
    "EXP03": ("local-lock", "barrier", 2, 1, 2, 0, 2),
    "EXP04a": ("conditional", "none", 2, 1, 2, 0, 1),
    "EXP04b": ("conditional", "collision", 1, 1, 1, 0, 0),
    "EXP05a": ("transactional", "none", 2, 1, 2, 0, 1),
    "EXP05b": ("transactional", "none", 2, 10, 100, 0, 10),
    "EXP05c": ("transactional", "collision", 1, 1, 1, 1, 0),
}
PRODUCT = "headphone-001"
COLLISION = "experiment-collision-headphone-001"
COLLISION_TIME = "2026-01-01T00:00:00Z"
SUMMARY = ("run_id phase experiment repetition environment commit started_at_utc java_runtime "
           "spring_boot strategy fixture instances ports initial_stock baseline_orders attempts "
           "confirmed out_of_stock technical_failures expected_technical_failures final_stock "
           "final_orders new_orders oversold_units nonnegative_stock no_overselling inventory_balance "
           "baseline_unchanged confirmed_ids_match expected_outcome_matches").split()
ATTEMPTS = "run_id attempt port outcome http_status order_id detail".split()
ORDERS = "run_id snapshot order_id product_id created_at_utc".split()
BARRIER = "run_id arrival port observed_stock".split()


class AuditError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise AuditError(message)


def read_rows(path, fields):
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        require(reader.fieldnames == fields, f"{path}: unexpected header")
        rows = list(reader)
    require(all(None not in row and None not in row.values() for row in rows),
            f"{path}: malformed row")
    return rows


def status_complete(path):
    require(path.read_text(encoding="utf-8").strip() == "COMPLETE", f"{path}: incomplete")


def utc(value):
    require(value.endswith("Z"), f"Expected UTC timestamp: {value}")
    require(re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,9})?Z", value) is not None,
            f"Invalid UTC timestamp: {value}")
    # Java Instant uses up to nine fractional digits. Normalize to six for Python 3.10.
    normalized = re.sub(r"\.(\d+)Z$", lambda m: "." + m.group(1).ljust(6, "0")[:6] + "Z", value)
    return datetime.fromisoformat(normalized.replace("Z", "+00:00"))


def equal(row, key, value):
    expected = str(value).lower() if isinstance(value, bool) else str(value)
    require(row[key] == expected, f"{row.get('run_id', '?')}: {key}={row[key]!r}, expected {expected!r}")


def audit_run(directory, row, phase, commit, repetition, experiment):
    rid = f"{experiment}-r{repetition}"
    strategy, mode, instances, initial, attempts, final, expected_orders = PLANS[experiment]
    ports = [8080, 8081][:instances]
    status_complete(directory / "status.txt")
    require(read_rows(directory / "summary.csv", SUMMARY) == [row], f"{rid}: summary mismatch")
    for key, value in {
        "run_id": rid, "phase": phase, "experiment": experiment, "repetition": repetition,
        "environment": "local", "commit": commit, "strategy": strategy, "fixture": mode,
        "instances": instances, "ports": ";".join(map(str, ports)), "initial_stock": initial,
        "attempts": attempts, "final_stock": final,
    }.items():
        equal(row, key, value)
    utc(row["started_at_utc"])
    require(row["java_runtime"].startswith("25.") and bool(row["spring_boot"]), f"{rid}: runtime metadata")

    attempt_rows = read_rows(directory / "attempts.csv", ATTEMPTS)
    require(len(attempt_rows) == attempts, f"{rid}: attempt count")
    confirmed_ids = []
    counts = Counter()
    for index, attempt in enumerate(attempt_rows, 1):
        for key, value in {"run_id": rid, "attempt": index, "port": ports[(index - 1) % instances]}.items():
            equal(attempt, key, value)
        outcome = attempt["outcome"]
        counts[outcome] += 1
        if outcome == "CONFIRMED":
            equal(attempt, "http_status", 201)
            require(bool(attempt["order_id"]), f"{rid}: missing confirmed order ID")
            confirmed_ids.append(attempt["order_id"])
        elif outcome == "OUT_OF_STOCK":
            equal(attempt, "http_status", 409)
            equal(attempt, "detail", "OUT_OF_STOCK")
            equal(attempt, "order_id", "")
        elif outcome == "TECHNICAL_FAILURE":
            equal(attempt, "http_status", 500)
            equal(attempt, "detail", "INTERNAL_ERROR")
            equal(attempt, "order_id", "")
        else:
            raise AuditError(f"{rid}: unknown outcome {outcome}")

    expected_technical = int(mode == "collision")
    require(counts["CONFIRMED"] == expected_orders
            and counts["TECHNICAL_FAILURE"] == expected_technical
            and counts["OUT_OF_STOCK"] == attempts - expected_orders - expected_technical,
            f"{rid}: outcome differs from planned hypothesis")
    require(len(set(confirmed_ids)) == len(confirmed_ids), f"{rid}: duplicate confirmation ID")

    snapshots = {"before": {}, "after": {}}
    for order in read_rows(directory / "orders.csv", ORDERS):
        equal(order, "run_id", rid)
        equal(order, "product_id", PRODUCT)
        utc(order["created_at_utc"])
        kind, oid = order["snapshot"], order["order_id"]
        require(kind in snapshots and bool(oid), f"{rid}: invalid snapshot/order ID")
        require(oid not in snapshots[kind], f"{rid}: duplicate persisted ID")
        snapshots[kind][oid] = (order["product_id"], order["created_at_utc"])
    before, after = snapshots["before"], snapshots["after"]
    expected_before = {COLLISION: (PRODUCT, COLLISION_TIME)} if mode == "collision" else {}
    require(before == expected_before, f"{rid}: unexpected baseline")
    unchanged = all(after.get(oid) == value for oid, value in before.items())
    new_ids = set(after) - set(before)
    matching = set(confirmed_ids) == new_ids
    require(unchanged and matching and len(new_ids) == expected_orders, f"{rid}: persisted order mismatch")

    reads = read_rows(directory / "barrier.csv", BARRIER)
    if mode == "barrier":
        require(len(reads) == 2, f"{rid}: barrier arrival count")
        for i, arrival in enumerate(reads, 1):
            equal(arrival, "run_id", rid)
            equal(arrival, "arrival", i)
            equal(arrival, "observed_stock", 1)
        require(sorted(int(a["port"]) for a in reads) == sorted(ports if instances == 2 else ports * 2),
                f"{rid}: barrier participants mismatch")
    else:
        require(not reads, f"{rid}: unexpected barrier arrivals")

    for key, value in {
        "baseline_orders": len(before), "final_orders": len(after), "new_orders": len(new_ids),
        "confirmed": counts["CONFIRMED"], "out_of_stock": counts["OUT_OF_STOCK"],
        "technical_failures": counts["TECHNICAL_FAILURE"], "expected_technical_failures": expected_technical,
        "oversold_units": max(0, len(new_ids) - initial), "nonnegative_stock": final >= 0,
        "no_overselling": len(new_ids) <= initial, "inventory_balance": final + len(new_ids) == initial,
        "baseline_unchanged": unchanged, "confirmed_ids_match": matching, "expected_outcome_matches": True,
    }.items():
        equal(row, key, value)

    # Logs independently corroborate the stock values and the child process layout.
    prepare = (directory / "prepare.log").read_text(encoding="utf-8")
    scenario = "C" if mode == "collision" else ("B" if initial == 10 else "A")
    require(f"Scenario {scenario} prepared and verified. Initial stock: {initial}." in prepare,
            f"{rid}: preparation marker absent")
    log = (directory / "run.log").read_text(encoding="utf-8")
    require(f"BASELINE experiment={experiment} Snapshot[stock={initial}, orders=[" in log,
            f"{rid}: initial stock not corroborated")
    require(f"FINAL stock={final} newOrders={len(new_ids)} existingOrders={len(before)}" in log,
            f"{rid}: final stock not corroborated")
    require(f"CONTROLLED_RESULT {experiment} verified" in log and "BUILD SUCCESS" in log,
            f"{rid}: successful run marker absent")
    ready = re.findall(r"^CONTROLLED_READY pid=(\d+) port=(\d+)\s*$", log, re.MULTILINE)
    require(sorted(int(port) for _, port in ready) == ports
            and len({pid for pid, _ in ready}) == instances, f"{rid}: child process mismatch")
    for pid, port in ready:
        child = (directory / "children" / f"server-{port}.log").read_text(encoding="utf-8")
        require(f"CONTROLLED_READY pid={pid} port={port}" in child, f"{rid}: child log mismatch")
        if mode == "collision":
            rejection = "ConditionalCheckFailedException" if strategy == "conditional" else "TransactionCanceledException"
            require(rejection in child and "ConditionalCheckFailed" in child, f"{rid}: collision rejection absent")
    if mode == "barrier":
        require("READ_BARRIER all reads completed before either write:" in log, f"{rid}: barrier log absent")
    return counts


def audit_batch(batch):
    status_complete(batch / "status.txt")
    meta = (batch / "environment.txt").read_text(encoding="utf-8")
    fields = {}
    for line in meta.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            require(key not in fields, f"Duplicate metadata key: {key}")
            fields[key] = value
    for key in ("phase", "commit", "repetitions", "started_at_utc", "environment", "product", "region",
                "configured_sdk_bom", "configured_dynamodb_image", "configured_cli_image",
                "running_dynamodb_image_id", "cli_image_id", "maven_wrapper_config"):
        require(bool(fields.get(key)), f"Missing batch metadata: {key}")
    phase = fields["phase"]
    commit = fields["commit"]
    require(phase in ("smoke", "formal"), "Unknown phase")
    repetitions = 1 if phase == "smoke" else 3
    require(fields["repetitions"] == str(repetitions), "Incorrect repetition metadata")
    require(re.fullmatch(r"[0-9a-f]{40}", commit) is not None, "Invalid commit")
    require(fields["environment"] == "local" and fields["product"] == PRODUCT
            and fields["region"] == "us-east-1", "Not the local lab")
    require(fields["configured_sdk_bom"] == "2.59.16"
            and fields["configured_dynamodb_image"] == "amazon/dynamodb-local:3.3.1"
            and fields["configured_cli_image"] == "amazon/aws-cli:2.31.0", "Unexpected configured versions")
    for key in ("running_dynamodb_image_id", "cli_image_id"):
        require(re.fullmatch(r"sha256:[0-9a-f]{64}", fields[key]) is not None, f"Invalid {key}")
    batch_start = utc(fields["started_at_utc"])
    rows = read_rows(batch / "summary.csv", SUMMARY)
    ids = [f"{experiment}-r{rep}" for rep in range(1, repetitions + 1) for experiment in PLANS]
    require([row["run_id"] for row in rows] == ids, "Missing, duplicated or out-of-order matrix rows")
    require({p.name for p in batch.iterdir() if p.is_dir()} == set(ids), "Unexpected run directories")
    require(len({(r["java_runtime"], r["spring_boot"]) for r in rows}) == 1, "Mixed runtime versions")
    total = Counter()
    previous = batch_start
    for row in rows:
        started = utc(row["started_at_utc"])
        require(started >= previous, "Run timestamps are out of sequence")
        previous = started
        total.update(audit_run(batch / row["run_id"], row, phase, commit,
                               int(row["repetition"]), row["experiment"]))
    return phase, len(rows), total


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", type=Path, help="Completed smoke or formal batch directory")
    args = parser.parse_args()
    try:
        phase, runs, total = audit_batch(args.batch)
    except (OSError, ValueError, KeyError, csv.Error) as exc:
        print(f"EVIDENCE_INVALID: {exc}", file=sys.stderr)
        return 1
    print(f"EVIDENCE_VERIFIED phase={phase} runs={runs} attempts={sum(total.values())} "
          f"confirmed={total['CONFIRMED']} out_of_stock={total['OUT_OF_STOCK']} "
          f"technical_failures={total['TECHNICAL_FAILURE']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
