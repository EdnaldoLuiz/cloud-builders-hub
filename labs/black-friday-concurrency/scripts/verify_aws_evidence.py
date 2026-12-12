#!/usr/bin/env python3
"""Read-only integrity audit for managed DynamoDB observations, not hypothesis approval."""
import argparse
import csv
import re
import sys
from collections import Counter
from pathlib import Path
from verify_evidence import (PLANS, PRODUCT, COLLISION, COLLISION_TIME, SUMMARY, ATTEMPTS, ORDERS,
                             BARRIER, AuditError, require, read_rows, utc, equal)


def audit_run(directory, row, phase, commit, repetition, experiment):
    rid = f"{experiment}-r{repetition}"
    strategy, mode, instances, initial, attempts, expected_stock, expected_orders = PLANS[experiment]
    ports = [8080, 8081][:instances]
    require(read_rows(directory / "summary.csv", SUMMARY) == [row], f"{rid}: summary mismatch")
    for key, value in {
        "run_id": rid, "phase": phase, "experiment": experiment, "repetition": repetition,
        "environment": "aws-local-jvm", "commit": commit, "strategy": strategy, "fixture": mode,
        "instances": instances, "ports": ";".join(map(str, ports)), "initial_stock": initial,
        "attempts": attempts,
    }.items():
        equal(row, key, value)
    utc(row["started_at_utc"])
    require(row["java_runtime"].startswith("25.") and bool(row["spring_boot"]), "Missing runtime")
    final = int(row["final_stock"])
    attempts_rows = read_rows(directory / "attempts.csv", ATTEMPTS)
    require(len(attempts_rows) == attempts, "Incomplete attempt records")
    counts, confirmed = Counter(), []
    for index, attempt in enumerate(attempts_rows, 1):
        for key, value in {"run_id": rid, "attempt": index, "port": ports[(index-1) % instances]}.items():
            equal(attempt, key, value)
        outcome = attempt["outcome"]
        counts[outcome] += 1
        if outcome == "CONFIRMED":
            equal(attempt, "http_status", 201)
            require(bool(attempt["order_id"]), "Missing confirmation ID")
            confirmed.append(attempt["order_id"])
        elif outcome == "OUT_OF_STOCK":
            equal(attempt, "http_status", 409)
            equal(attempt, "detail", "OUT_OF_STOCK")
            equal(attempt, "order_id", "")
        elif outcome == "TECHNICAL_FAILURE":
            equal(attempt, "order_id", "")
            status = attempt["http_status"]
            require(not status or re.fullmatch(r"[1-5][0-9]{2}", status), "Invalid HTTP status")
            require(bool(attempt["detail"]) and not (status == "409" and attempt["detail"] == "OUT_OF_STOCK"),
                    "Invalid technical classification")
        else:
            raise AuditError("Unknown outcome")

    snapshots = {"before": {}, "after": {}}
    for order in read_rows(directory / "orders.csv", ORDERS):
        equal(order, "run_id", rid)
        equal(order, "product_id", PRODUCT)
        utc(order["created_at_utc"])
        kind, oid = order["snapshot"], order["order_id"]
        require(kind in snapshots and bool(oid) and oid not in snapshots[kind], "Invalid snapshot")
        snapshots[kind][oid] = (order["product_id"], order["created_at_utc"])
    before, after = snapshots["before"], snapshots["after"]
    require(before == ({COLLISION: (PRODUCT, COLLISION_TIME)} if mode == "collision" else {}),
            "Incorrect baseline")
    unchanged = all(after.get(oid) == value for oid, value in before.items())
    new_ids = set(after) - set(before)
    matching = sorted(confirmed) == sorted(new_ids)
    new = len(new_ids)

    reads = read_rows(directory / "barrier.csv", BARRIER)
    for index, item in enumerate(reads, 1):
        equal(item, "run_id", rid)
        equal(item, "arrival", index)
        int(item["observed_stock"])
        int(item["port"])
    barrier_matches = (not reads if mode != "barrier" else
        sorted(int(a["port"]) for a in reads) == sorted(ports if instances == 2 else ports * 2)
        and all(a["observed_stock"] == "1" for a in reads))
    prepare = (directory / "prepare.log").read_text(encoding="utf-8")
    scenario = "C" if mode == "collision" else "B" if initial == 10 else "A"
    require(f"SCENARIO_VERIFIED scenario={scenario} stock={initial} baseline_orders={len(before)}" in prepare,
            "Missing preparation marker")
    log = (directory / "run.log").read_text(encoding="utf-8")
    require("MANAGED_PREFLIGHT verified dedicated tables and account" in log, "Missing managed preflight")
    require(f"BASELINE experiment={experiment} Snapshot[stock={initial}, orders=[" in log, "Missing baseline")
    require(f"FINAL stock={final} newOrders={new} existingOrders={len(after)-new}" in log, "Missing final snapshot")
    ready = re.findall(r"^CONTROLLED_READY pid=(\d+) port=(\d+)\s*$", log, re.MULTILINE)
    require(sorted(int(port) for _, port in ready) == ports and len({pid for pid, _ in ready}) == instances,
            "Child process mismatch")
    collision_verified = False
    for pid, port in ready:
        child = (directory / "children" / f"server-{port}.log").read_text(encoding="utf-8")
        require(f"CONTROLLED_READY pid={pid} port={port}" in child, "Child log mismatch")
        if mode == "collision":
            collision_verified = ("ConditionalCheckFailedException" in child if strategy == "conditional"
                                  else "TransactionCanceledException" in child and "ConditionalCheckFailed" in child)
    expected_tech = int(mode == "collision")
    collision_matches = mode != "collision" or (collision_verified and len(attempts_rows) == 1
        and attempts_rows[0]["http_status"] == "500" and attempts_rows[0]["detail"] == "INTERNAL_ERROR")
    expected = (final == expected_stock and new == expected_orders and unchanged and matching
                and barrier_matches and collision_matches and counts["CONFIRMED"] == expected_orders
                and counts["OUT_OF_STOCK"] == attempts-expected_orders-expected_tech
                and counts["TECHNICAL_FAILURE"] == expected_tech)
    for key, value in {
        "baseline_orders": len(before), "final_orders": len(after), "new_orders": new,
        "confirmed": counts["CONFIRMED"], "out_of_stock": counts["OUT_OF_STOCK"],
        "technical_failures": counts["TECHNICAL_FAILURE"], "expected_technical_failures": expected_tech,
        "oversold_units": max(0, new-initial), "nonnegative_stock": final >= 0,
        "no_overselling": new <= initial, "inventory_balance": final+new == initial,
        "baseline_unchanged": unchanged, "confirmed_ids_match": matching,
        "expected_outcome_matches": expected,
    }.items():
        equal(row, key, value)
    status = (directory / "status.txt").read_text().strip()
    require(status == ("COMPLETE" if expected else "DIVERGED"), "Incorrect run status")
    if expected:
        require(f"CONTROLLED_RESULT {experiment} verified" in log and "BUILD SUCCESS" in log,
                "Missing successful run markers")
    else:
        require("BUILD FAILURE" in log and "Observed result differs from the planned hypothesis" in log,
                "Missing controlled divergence marker")
    if mode == "barrier" and barrier_matches:
        require("READ_BARRIER all reads completed before either write:" in log, "Missing barrier marker")
    return counts, expected


def audit_batch(batch):
    status = (batch / "status.txt").read_text().strip()
    require(status in ("COMPLETE", "DIVERGED"), "Incomplete or failed batch; retain for manual reconciliation")
    fields = {}
    for line in (batch / "environment.txt").read_text().splitlines():
        key, value = line.split("=", 1)
        require(key not in fields and bool(value), "Duplicate or empty metadata")
        fields[key] = value
    phase, commit = fields["phase"], fields["commit"]
    require(phase in ("smoke", "formal") and re.fullmatch(r"[0-9a-f]{40}", commit), "Invalid phase or commit")
    repetitions = 1 if phase == "smoke" else 3
    for key, value in {"environment": "aws-local-jvm", "region": "us-east-1", "product": PRODUCT,
                       "repetitions": str(repetitions), "capacity_mode": "PAY_PER_REQUEST",
                       "app_execution": "local-jvm", "configured_sdk_bom": "2.59.16"}.items():
        require(fields.get(key) == value, f"Unexpected metadata: {key}")
    previous = utc(fields["started_at_utc"])
    rows = read_rows(batch / "summary.csv", SUMMARY)
    ids = [f"{exp}-r{rep}" for rep in range(1, repetitions+1) for exp in PLANS]
    require(0 < len(rows) <= len(ids) and [r["run_id"] for r in rows] == ids[:len(rows)],
            "Missing, duplicate or out-of-order observations")
    require({p.name for p in batch.iterdir() if p.is_dir()} == set(ids[:len(rows)]), "Unexpected run directories")
    require(len({(r["java_runtime"], r["spring_boot"]) for r in rows}) == 1, "Mixed runtime versions")
    total, matches = Counter(), []
    for row in rows:
        started = utc(row["started_at_utc"])
        require(started >= previous, "Out-of-order timestamps")
        previous = started
        counts, expected = audit_run(batch / row["run_id"], row, phase, commit,
                                     int(row["repetition"]), row["experiment"])
        total.update(counts)
        matches.append(expected)
    if status == "COMPLETE":
        require(len(rows) == len(ids) and all(matches), "Incomplete or divergent complete batch")
    else:
        require(all(matches[:-1]) and not matches[-1], "Divergence must terminate the batch")
    return phase, status, len(rows), total


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", type=Path)
    args = parser.parse_args()
    try:
        phase, status, runs, total = audit_batch(args.batch)
    except (OSError, ValueError, KeyError, csv.Error) as exc:
        print(f"AWS_EVIDENCE_INVALID: {exc}", file=sys.stderr)
        return 1
    print(f"AWS_EVIDENCE_VERIFIED phase={phase} status={status} runs={runs} attempts={sum(total.values())} "
          f"confirmed={total['CONFIRMED']} out_of_stock={total['OUT_OF_STOCK']} "
          f"technical_failures={total['TECHNICAL_FAILURE']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
