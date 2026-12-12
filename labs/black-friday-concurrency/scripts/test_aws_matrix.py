"""Offline synthetic managed audit and orchestration checks."""
import csv
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch, PropertyMock
import contextlib
import io
import verify_aws_evidence as audit
import verify_evidence as local
import run_aws_experiment_matrix as matrix
import prepare_aws_experiment as prep
import test_verify_evidence as synthetic


class ManagedEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.fixture = synthetic.EvidenceAuditTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.batch = self.fixture.batch
        meta = self.batch / "environment.txt"
        meta.write_text(meta.read_text().replace("environment=local", "environment=aws-local-jvm")
                        + "\ncapacity_mode=PAY_PER_REQUEST\napp_execution=local-jvm\n")
        for path in [self.batch / "summary.csv", *self.batch.glob("*/summary.csv")]:
            path.write_text(path.read_text().replace(",local,", ",aws-local-jvm,"))
        for directory in self.batch.glob("EXP*"):
            path = directory / "prepare.log"
            exp = directory.name.split("-")[0]
            plan = local.PLANS[exp]
            path.write_text(f"SCENARIO_VERIFIED scenario={matrix.scenario(exp)} stock={plan[3]} "
                            f"baseline_orders={int(plan[1]=='collision')}\n")
            log = directory / "run.log"
            log.write_text("MANAGED_PREFLIGHT verified dedicated tables and account\n" + log.read_text())

    def test_complete_managed(self):
        phase, status, runs, total = audit.audit_batch(self.batch)
        self.assertEqual(("smoke", "COMPLETE", 8, 112), (phase, status, runs, sum(total.values())))

    def test_local_auditor_rejects_managed(self):
        with self.assertRaises(local.AuditError):
            local.audit_batch(self.batch)

    def test_missing_preflight(self):
        path = self.batch / "EXP01-r1" / "run.log"
        path.write_text(path.read_text().replace("MANAGED_PREFLIGHT verified dedicated tables and account", ""))
        with self.assertRaises(local.AuditError):
            audit.audit_batch(self.batch)

    def test_false_summary_rejected(self):
        for path in (self.batch / "EXP01-r1" / "summary.csv", self.batch / "summary.csv"):
            path.write_text(path.read_text().replace(",true,false,false,true,true,true", ",true,true,false,true,true,true", 1))
        with self.assertRaises(local.AuditError):
            audit.audit_batch(self.batch)

    def test_divergence_preserved(self):
        # Simulate the first run having two technical timeouts, no persisted orders.
        import shutil
        for directory in self.batch.glob("EXP*"):
            if directory.name != "EXP01-r1":
                shutil.rmtree(directory)
        d = self.batch / "EXP01-r1"
        row = local.read_rows(d / "summary.csv", local.SUMMARY)[0]
        row.update(confirmed="0", out_of_stock="0", technical_failures="2", final_stock="1",
                   final_orders="0", new_orders="0", oversold_units="0", no_overselling="true",
                   inventory_balance="true", expected_outcome_matches="false")
        for path in (d / "summary.csv", self.batch / "summary.csv"):
            with path.open("w", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=local.SUMMARY)
                writer.writeheader()
                writer.writerow(row)
        self.fixture.csv(d / "attempts.csv", local.ATTEMPTS, [
            ["EXP01-r1", i, 8080, "TECHNICAL_FAILURE", "", "", "HttpTimeoutException: outcome unknown"]
            for i in (1, 2)])
        self.fixture.csv(d / "orders.csv", local.ORDERS, [])
        for path in (d / "status.txt", self.batch / "status.txt"):
            path.write_text("DIVERGED\n")
        log = d / "run.log"
        log.write_text(log.read_text().replace("FINAL stock=0 newOrders=2", "FINAL stock=1 newOrders=0")
                       .replace("CONTROLLED_RESULT EXP01 verified", "Observed result differs from the planned hypothesis")
                       .replace("BUILD SUCCESS", "BUILD FAILURE"))
        _, status, count, total = audit.audit_batch(self.batch)
        self.assertEqual(("DIVERGED", 1, 2), (status, count, total["TECHNICAL_FAILURE"]))
        (self.batch / "status.txt").write_text("COMPLETE\n")
        with self.assertRaises(local.AuditError):
            audit.audit_batch(self.batch)

    def test_incomplete_batch_rejected(self):
        (self.batch / "status.txt").write_text("FAILED\n")
        with self.assertRaises(local.AuditError):
            audit.audit_batch(self.batch)


class MatrixTests(unittest.TestCase):
    config = prep.Config("123456789012", "drop-lab", "operator", "test-owner")

    def test_scenarios(self):
        self.assertEqual(["A", "A", "A", "A", "C", "A", "B", "C"],
                         [matrix.scenario(exp) for exp in local.PLANS])

    def test_confirmation_before_any_calls(self):
        with patch.object(matrix, "local_prerequisites") as check, self.assertRaises(prep.Refusal):
            matrix.run_matrix(self.config, "app", 1, "wrong", True)
        check.assert_not_called()

    def test_same_profile_refused(self):
        with patch.object(matrix, "local_prerequisites") as check, self.assertRaises(prep.Refusal):
            matrix.run_matrix(self.config, "operator", 1, self.config.confirmation, True)
        check.assert_not_called()

    def test_child_env_has_explicit_settings(self):
        with patch.dict(prep.os.environ, {"AWS_ACCESS_KEY_ID": "fake", "LAB_AWS_NAME": "wrong",
                                         "JAVA_TOOL_OPTIONS": "-bad", "SPRING_PROFILES_ACTIVE": "local"}):
            env = matrix.runner_environment(self.config, "app", "drop-lab-assets-example")
        self.assertEqual("drop-lab", env["LAB_AWS_NAME"])
        self.assertEqual("app", env["LAB_AWS_APP_PROFILE"])
        for key in ("AWS_ACCESS_KEY_ID", "JAVA_TOOL_OPTIONS", "SPRING_PROFILES_ACTIVE"):
            self.assertNotIn(key, env)

    def test_workload_failure_preserves_marker_and_blocks_next_reset(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state_dir = root / "state"
            state_dir.mkdir()
            with patch.object(prep.Config, "directory", new_callable=PropertyMock, return_value=state_dir), \
                    patch.object(matrix, "ROOT", root), \
                    patch.object(matrix, "local_prerequisites", return_value=("a"*40, "2.59.16")), \
                    patch.object(prep, "lifecycle_lock", return_value=contextlib.nullcontext(state_dir/"terraform.tfstate")), \
                    patch.object(prep, "read_inventory", return_value=["instance1", "instance2"]), \
                    patch.object(matrix, "bucket_from_state", return_value="drop-lab-assets-example"), \
                    patch.object(prep, "Aws"), patch.object(prep, "verify_identity"), \
                    patch.object(matrix, "verify_bucket"), patch.object(prep, "verify_stopped_instances"), \
                    patch.object(prep, "verify_local_ports"), patch.object(prep, "reset") as reset, \
                    patch.object(matrix, "workload", return_value=1), \
                    contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(FileNotFoundError):
                    matrix.run_matrix(self.config, "app", 1, self.config.confirmation, True)
                reset.assert_called_once()
                marker = state_dir / "matrix-in-progress"
                self.assertTrue(marker.is_file())
                batch = Path(marker.read_text().strip())
                self.assertEqual("FAILED", (batch / "status.txt").read_text().strip())
                with self.assertRaises(prep.Refusal):
                    matrix.run_matrix(self.config, "app", 1, self.config.confirmation, True)
                reset.assert_called_once()

    def test_recovery_marker_blocks_new_run(self):
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(prep.Config, "directory", new_callable=PropertyMock) as directory, \
                patch.object(matrix, "local_prerequisites", return_value=("a"*40, "2.59.16")), \
                patch.object(prep, "lifecycle_lock", return_value=contextlib.nullcontext(Path(tmp)/"state")), \
                patch.object(prep, "read_inventory") as read:
            directory.return_value = Path(tmp)
            (Path(tmp)/"matrix-in-progress").write_text("prior")
            with self.assertRaises(prep.Refusal):
                matrix.run_matrix(self.config, "app", 1, self.config.confirmation, True)
            read.assert_not_called()


if __name__ == "__main__":
    unittest.main()
