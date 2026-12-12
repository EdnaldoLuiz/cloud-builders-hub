"""Synthetic fixtures only; no real experiment measurements or database access."""
import csv
import tempfile
import unittest
from pathlib import Path

import verify_evidence as audit


class EvidenceAuditTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.batch = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.commit = "a" * 40
        self.time = "2026-01-02T00:00:00Z"
        self.write(self.batch / "status.txt", "COMPLETE\n")
        self.write(self.batch / "environment.txt", "\n".join([
            "phase=smoke", f"commit={self.commit}", "repetitions=1",
            f"started_at_utc={self.time}", "environment=local", "product=headphone-001",
            "region=us-east-1", "configured_sdk_bom=2.59.16",
            "configured_dynamodb_image=amazon/dynamodb-local:3.3.1",
            "configured_cli_image=amazon/aws-cli:2.31.0", "running_dynamodb_image_id=sha256:" + "b"*64,
            "cli_image_id=sha256:" + "c"*64, "maven_wrapper_config=synthetic",
        ]))
        rows = [self.make_run(exp, plan) for exp, plan in audit.PLANS.items()]
        self.csv(self.batch / "summary.csv", audit.SUMMARY, rows)

    @staticmethod
    def write(path, value):
        path.write_text(value, encoding="utf-8")

    @staticmethod
    def csv(path, header, rows):
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(header)
            writer.writerows(rows)

    def make_run(self, experiment, plan):
        strategy, mode, instances, initial, attempts, final, new = plan
        rid = f"{experiment}-r1"
        d = self.batch / rid
        (d / "children").mkdir(parents=True)
        self.write(d / "status.txt", "COMPLETE\n")
        ports = [8080, 8081][:instances]
        tech = int(mode == "collision")
        reject = attempts - new - tech
        boolstr = lambda b: str(b).lower()
        summary = [rid, "smoke", experiment, 1, "local", self.commit, self.time, "25.0.5", "4.0.10",
                   strategy, mode, instances, ";".join(map(str, ports)), initial, tech, attempts, new,
                   reject, tech, tech, final, new + tech, new, max(0, new-initial), boolstr(final >= 0),
                   boolstr(new <= initial), boolstr(final+new == initial), "true", "true", "true"]
        self.csv(d / "summary.csv", audit.SUMMARY, [summary])
        attempts_rows = []
        orders = []
        if tech:
            for snapshot in ("before", "after"):
                orders.append([rid, snapshot, audit.COLLISION, audit.PRODUCT, audit.COLLISION_TIME])
        for i in range(1, attempts + 1):
            port = ports[(i-1) % instances]
            if i <= new:
                oid = f"synthetic-{i}"
                attempts_rows.append([rid, i, port, "CONFIRMED", 201, oid, "created"])
                orders.append([rid, "after", oid, audit.PRODUCT, self.time])
            elif tech:
                attempts_rows.append([rid, i, port, "TECHNICAL_FAILURE", 500, "", "INTERNAL_ERROR"])
            else:
                attempts_rows.append([rid, i, port, "OUT_OF_STOCK", 409, "", "OUT_OF_STOCK"])
        self.csv(d / "attempts.csv", audit.ATTEMPTS, attempts_rows)
        self.csv(d / "orders.csv", audit.ORDERS, orders)
        self.csv(d / "barrier.csv", audit.BARRIER,
                 [[rid, i+1, port, 1] for i, port in enumerate(ports if instances == 2 else ports*2)]
                 if mode == "barrier" else [])
        scenario = "C" if tech else ("B" if initial == 10 else "A")
        self.write(d / "prepare.log", f"Scenario {scenario} prepared and verified. Initial stock: {initial}.\n")
        log = [f"BASELINE experiment={experiment} Snapshot[stock={initial}, orders=[]]"]
        for i, port in enumerate(ports, 1):
            marker = f"CONTROLLED_READY pid={i} port={port}"
            log.append(marker)
            self.write(d / "children" / f"server-{port}.log",
                       marker + "\nConditionalCheckFailedException TransactionCanceledException ConditionalCheckFailed\n")
        if mode == "barrier":
            log.append("READ_BARRIER all reads completed before either write:")
        log.extend([f"FINAL stock={final} newOrders={new} existingOrders={tech}",
                    f"CONTROLLED_RESULT {experiment} verified", "BUILD SUCCESS"])
        self.write(d / "run.log", "\n".join(log))
        return summary

    def test_complete_smoke(self):
        phase, runs, totals = audit.audit_batch(self.batch)
        self.assertEqual(("smoke", 8, 112), (phase, runs, sum(totals.values())))
        self.assertEqual((17, 93, 2), tuple(totals[k] for k in ("CONFIRMED", "OUT_OF_STOCK", "TECHNICAL_FAILURE")))

    def test_missing_attempt_rejected(self):
        path = self.batch / "EXP05b-r1" / "attempts.csv"
        self.write(path, "\n".join(path.read_text().splitlines()[:-1]) + "\n")
        with self.assertRaises(audit.AuditError):
            audit.audit_batch(self.batch)

    def test_wrong_order_id_rejected(self):
        path = self.batch / "EXP02-r1" / "orders.csv"
        self.write(path, path.read_text().replace("synthetic-1", "different"))
        with self.assertRaises(audit.AuditError):
            audit.audit_batch(self.batch)

    def test_wrong_barrier_stock_rejected(self):
        path = self.batch / "EXP03-r1" / "barrier.csv"
        self.write(path, path.read_text().replace(",8081,1", ",8081,2"))
        with self.assertRaises(audit.AuditError):
            audit.audit_batch(self.batch)

    def test_incomplete_batch_rejected(self):
        self.write(self.batch / "status.txt", "FAILED\n")
        with self.assertRaises(audit.AuditError):
            audit.audit_batch(self.batch)

    def test_changed_collision_baseline_rejected(self):
        path = self.batch / "EXP05c-r1" / "orders.csv"
        lines = path.read_text().splitlines()
        lines[-1] = lines[-1].replace(audit.COLLISION_TIME, self.time)
        self.write(path, "\n".join(lines) + "\n")
        with self.assertRaises(audit.AuditError):
            audit.audit_batch(self.batch)

    def test_summary_mismatch_rejected(self):
        path = self.batch / "EXP01-r1" / "summary.csv"
        self.write(path, path.read_text().replace("naive", "transactional"))
        with self.assertRaises(audit.AuditError):
            audit.audit_batch(self.batch)


if __name__ == "__main__":
    unittest.main()
