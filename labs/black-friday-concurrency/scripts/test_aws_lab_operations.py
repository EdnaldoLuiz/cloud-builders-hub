"""Offline operational lifecycle tests; all AWS calls mocked."""
import argparse
import contextlib
import io
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import MagicMock, PropertyMock, patch

import aws_lab as lab
import aws_lab_deploy as deploy
import aws_lab_operations as ops
import prepare_aws_experiment as prep
from test_aws_lab import CONFIG
from test_aws_lab_deploy import IDS, BUCKET


CHECKSUM = "b"*64
RECORD = {"instance_ids": IDS, "bucket": BUCKET, "sha256": CHECKSUM,
          "commit": "a"*40, "artifact_key": f"artifacts/{'a'*40}/{CHECKSUM}.jar",
          "strategy": "transactional"}


def named(state):
    return {f"{CONFIG.name}-app-0{i+1}": {"InstanceId": instance, "State": {"Name": state}}
            for i, instance in enumerate(IDS)}


class OperationsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.directory = self.root / "state"
        self.directory.mkdir(mode=0o700)
        self.state = self.directory / "terraform.tfstate"
        self.state.write_text("synthetic state")
        self.state.chmod(0o600)
        self.patch_dir = patch.object(prep.Config, "directory", new_callable=PropertyMock,
                                      return_value=self.directory)
        self.patch_dir.start()
        self.addCleanup(self.patch_dir.stop)
        lab.write_json(self.directory/"deployment.json", RECORD)
        self.args = argparse.Namespace(confirm=CONFIG.confirmation, writers_stopped=True,
                                       instance="app-01")

    def test_deployment_record_bound_to_inventory(self):
        self.assertEqual(RECORD, ops.deployment_record(CONFIG, IDS, BUCKET))
        with self.assertRaises(prep.Refusal):
            ops.deployment_record(CONFIG, IDS, "foreign-bucket")
        lab.write_json(self.directory/"deployment.json", {**RECORD, "strategy": "naive"})
        with self.assertRaises(prep.Refusal):
            ops.deployment_record(CONFIG, IDS, BUCKET)

    def test_confirmation_before_lock(self):
        self.args.confirm = "wrong"
        with patch.object(prep, "lifecycle_lock") as lock, self.assertRaises(prep.Refusal):
            ops.change_state(CONFIG, self.args, "stop")
        lock.assert_not_called()

    def test_writer_ack_before_lock(self):
        self.args.writers_stopped = False
        with patch.object(prep, "lifecycle_lock") as lock, self.assertRaises(prep.Refusal):
            ops.change_state(CONFIG, self.args, "start")
        lock.assert_not_called()

    def test_active_session_refused(self):
        with patch.object(deploy, "cloud", return_value={"Sessions": [{"SessionId": "active"}]}):
            with self.assertRaises(prep.Refusal):
                ops.no_active_sessions(CONFIG, IDS)

    def test_online_agents_match_exact_inventory(self):
        with patch.object(deploy, "cloud", return_value={"InstanceInformationList": [
                {"InstanceId": IDS[0], "PingStatus": "Online"},
                {"InstanceId": IDS[1], "PingStatus": "ConnectionLost"}]}):
            self.assertEqual({IDS[0]}, ops.ssm_online(CONFIG, IDS))
        with patch.object(deploy, "cloud", return_value={"InstanceInformationList": [
                {"InstanceId": "unexpected", "PingStatus": "Online"}]}):
            with self.assertRaises(prep.Refusal):
                ops.ssm_online(CONFIG, IDS)

    def test_health_check_only_starts_when_requested(self):
        probe = ops.health_command(CHECKSUM)
        start = ops.health_command(CHECKSUM, start=True)
        self.assertIn("sha256sum -c", probe)
        self.assertIn("/api/products", probe)
        self.assertNotIn("systemctl enable", probe)
        self.assertLess(start.index("sha256sum -c"), start.index("systemctl enable --now"))
        self.assertNotIn("POST", start)
        self.assertIn("systemctl disable --now", ops.STOP_COMMAND)

    def test_exact_markers_required_from_both(self):
        ops.verify_outputs(dict.fromkeys(IDS, "DROP_STOPPED\n"), IDS, "DROP_STOPPED")
        for outputs in ({IDS[0]: "DROP_STOPPED"}, dict.fromkeys(IDS, "not-DROP_STOPPED")):
            with self.assertRaises(prep.Refusal):
                ops.verify_outputs(outputs, IDS, "DROP_STOPPED")

    def exercise(self, operation, output, state=None):
        aws = MagicMock()
        source = state or ("running" if operation == "stop" else "stopped")
        events = []
        aws.side_effect = lambda *a, **k: events.append(a[1])
        def shell(*a, **k):
            events.append("shell")
            return output
        with patch.object(prep, "lifecycle_lock", return_value=contextlib.nullcontext(self.state)), \
                patch.object(prep, "verify_local_ports"), \
                patch.object(ops, "inventory", return_value=(aws, IDS, BUCKET, named(source))), \
                patch.object(ops, "no_active_sessions"), \
                patch.object(ops, "ssm_online", return_value=set(IDS)), \
                patch.object(deploy, "send_shell", side_effect=shell), \
                patch.object(deploy, "wait_online"), \
                patch.object(ops, "wait_state") as wait, contextlib.redirect_stdout(io.StringIO()):
            ops.change_state(CONFIG, self.args, operation)
        return events, wait

    def test_stop_services_before_ec2_stop(self):
        events, wait = self.exercise("stop", dict.fromkeys(IDS, "DROP_STOPPED"))
        self.assertEqual(["shell", "stop-instances"], events)
        self.assertEqual("stopped", wait.call_args.args[3])
        self.assertFalse((self.directory/"lifecycle-in-progress").exists())
        self.assertEqual(2, len(list((self.directory/"backups").glob("*.tfstate"))))

    def test_start_ec2_before_health_no_reset(self):
        with patch.object(prep, "seed") as seed, patch.object(prep, "reset") as reset:
            events, wait = self.exercise("start", dict.fromkeys(IDS, f"DROP_READY sha256={CHECKSUM}"))
        self.assertEqual(["start-instances", "shell"], events)
        self.assertEqual("running", wait.call_args.args[3])
        seed.assert_not_called()
        reset.assert_not_called()
        self.assertFalse((self.directory/"lifecycle-in-progress").exists())

    def test_stop_failure_retains_marker_and_prevents_ec2_stop(self):
        aws = MagicMock()
        with patch.object(prep, "lifecycle_lock", return_value=contextlib.nullcontext(self.state)), \
                patch.object(prep, "verify_local_ports"), \
                patch.object(ops, "inventory", return_value=(aws, IDS, BUCKET, named("running"))), \
                patch.object(ops, "no_active_sessions"), \
                patch.object(ops, "ssm_online", return_value=set(IDS)), \
                patch.object(deploy, "send_shell", return_value={IDS[0]: "DROP_STOPPED"}):
            with self.assertRaises(prep.Refusal):
                ops.change_state(CONFIG, self.args, "stop")
        aws.assert_not_called()
        self.assertTrue((self.directory/"lifecycle-in-progress").exists())
        self.assertEqual(2, len(list((self.directory/"backups").glob("*.tfstate"))))

    def test_unexpected_transition_refused(self):
        with patch.object(deploy, "instances", return_value=named("terminated")):
            with self.assertRaises(prep.Refusal):
                ops.wait_state(None, CONFIG, IDS, "stopped", ("running", "stopping", "stopped"))

    def test_two_tunnels_use_distinct_ports_and_shared_lock(self):
        for index, host in enumerate(("app-01", "app-02")):
            self.args.instance = host
            with patch.object(prep, "lifecycle_lock", return_value=contextlib.nullcontext(self.state)) as lock, \
                    patch.object(ops, "inventory", return_value=(None, IDS, BUCKET, named("running"))), \
                    patch.object(ops, "ssm_online", return_value=set(IDS)), \
                    patch.object(ops.shutil, "which", return_value="/bin/session-manager-plugin"), \
                    patch.object(ops, "check_port") as port, \
                    patch.object(ops, "foreground_session") as foreground, contextlib.redirect_stdout(io.StringIO()):
                ops.connect(CONFIG, self.args)
            lock.assert_called_once_with(CONFIG, shared=True)
            port.assert_called_once_with(8080+index)
            args = foreground.call_args.args[0]
            self.assertEqual(IDS[index], args[args.index("--target")+1])
            self.assertIn("AWS-StartPortForwardingSession", args)

    def test_real_shared_lock_blocks_exclusive_lock(self):
        # Local filesystem only; no AWS credentials or calls.
        private = self.root / "home" / CONFIG.account / prep.REGION / CONFIG.name
        private.mkdir(parents=True, mode=0o700)
        for p in (private.parents[2], private.parents[1], private.parent, private):
            p.chmod(0o700)
        state = private / "terraform.tfstate"
        state.write_text("synthetic")
        state.chmod(0o600)
        with patch.object(prep.Config, "directory", new_callable=PropertyMock, return_value=private):
            with prep.lifecycle_lock(CONFIG, shared=True):
                with prep.lifecycle_lock(CONFIG, shared=True):
                    with self.assertRaises(prep.Refusal):
                        with prep.lifecycle_lock(CONFIG):
                            self.fail("exclusive lock unexpectedly acquired")

    def test_default_status_does_not_send_command(self):
        with patch.object(ops, "inventory", return_value=(None, IDS, BUCKET, named("running"))), \
                patch.object(ops, "ssm_online", return_value=set(IDS)), \
                patch.object(deploy, "send_shell") as shell, contextlib.redirect_stdout(io.StringIO()) as out:
            ops.status_locked(CONFIG, self.state, [], False)
        shell.assert_not_called()
        self.assertIn("current HTTP health not checked", out.getvalue())

    def test_explicit_status_probe_checks_both(self):
        with patch.object(ops, "inventory", return_value=(None, IDS, BUCKET, named("running"))), \
                patch.object(ops, "ssm_online", return_value=set(IDS)), \
                patch.object(deploy, "send_shell", return_value=dict.fromkeys(IDS, f"DROP_READY sha256={CHECKSUM}")) as shell, \
                contextlib.redirect_stdout(io.StringIO()) as out:
            ops.status_locked(CONFIG, self.state, [], True)
        shell.assert_called_once()
        self.assertNotIn("systemctl enable", shell.call_args.args[2])
        self.assertIn("both HTTP health checks", out.getvalue())

    def test_probe_blocked_during_recovery(self):
        with patch.object(ops, "inventory", return_value=(None, IDS, BUCKET, named("running"))), \
                patch.object(ops, "ssm_online", return_value=set(IDS)), \
                patch.object(deploy, "send_shell") as shell, contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(prep.Refusal):
                ops.status_locked(CONFIG, self.state, ["matrix-in-progress"], True)
        shell.assert_not_called()


if __name__ == "__main__":
    unittest.main()
