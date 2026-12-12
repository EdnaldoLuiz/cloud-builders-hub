"""Offline tests for the initial Lab Manager. No live calls or Terraform binary."""
import argparse
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, PropertyMock

import aws_lab as lab
import prepare_aws_experiment as prep


CONFIG = prep.Config("123456789012", "drop-lab", "operator", "test-owner")
VALUES = {
    "expected_account_id": CONFIG.account, "region": prep.REGION,
    "operator_profile": CONFIG.profile, "lab_name": CONFIG.name, "owner": CONFIG.owner,
    "bucket_suffix": "0123456789abcdef", "ami_id": "ami-0123456789abcdef0",
    "availability_zone": "us-east-1a",
}


def plan_data(action):
    return {"format_version": "1.2", "errored": False, "complete": True,
            "resource_changes": [{"address": address, "mode": "managed",
                                  "change": {"actions": list(action)}}
                                 for address in sorted(lab.ADDRESSES)]}


class LabManagerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.directory = self.root / "state"
        self.directory.mkdir(mode=0o700)
        self.state = self.directory / "terraform.tfstate"
        self.args = argparse.Namespace(confirm=CONFIG.confirmation, new_lab=True,
                                       ami=VALUES["ami_id"], az=VALUES["availability_zone"])

    def test_confirmation_rejects_before_any_calls(self):
        self.args.confirm = "wrong"
        with patch.object(lab, "configuration_fingerprint") as fingerprint, self.assertRaises(prep.Refusal):
            lab.plan(CONFIG, self.args)
        fingerprint.assert_not_called()

    def test_identity_matches_and_refuses_root(self):
        for account, arn in (("000000000000", "arn:aws:iam::000000000000:user/test"),
                             (CONFIG.account, f"arn:aws:iam::{CONFIG.account}:root")):
            with self.assertRaises(prep.Refusal):
                lab.check_identity(lambda *a, **k: {"Account": account, "Arn": arn}, CONFIG)
        lab.check_identity(lambda *a, **k: {"Account": CONFIG.account,
                           "Arn": f"arn:aws:sts::{CONFIG.account}:assumed-role/test/session"}, CONFIG)

    def test_private_json_round_trip(self):
        path = self.directory / "inputs.json"
        lab.write_json(path, VALUES)
        self.assertEqual(VALUES, lab.load_json(path))
        self.assertEqual(0o600, path.stat().st_mode & 0o777)
        path.chmod(0o644)
        with self.assertRaises(prep.Refusal):
            lab.load_json(path)

    def test_private_state_backup_preserves_bytes(self):
        self.state.write_text('{"private":"state"}')
        self.state.chmod(0o600)
        backup = lab.backup_state(self.state, self.directory)
        self.assertEqual(self.state.read_bytes(), backup.read_bytes())
        self.assertEqual(0o600, backup.stat().st_mode & 0o777)
        self.assertNotEqual(backup, lab.backup_state(self.state, self.directory))

    def test_recovery_markers_refuse_mutations(self):
        for name in ("matrix-in-progress", "lifecycle-in-progress"):
            marker = self.directory / name
            marker.write_text("reconcile")
            with self.assertRaises(prep.Refusal):
                lab.no_recovery_marker(self.directory)
            marker.unlink()

    def test_valid_initial_plan_counts(self):
        counts = lab.inspect_plan(plan_data(["create"]), True)
        self.assertEqual(len(lab.ADDRESSES), counts["create"])

    def test_rejects_destroy_replace_or_unknown(self):
        for action in (["delete"], ["delete", "create"], ["create", "delete"], ["forget"]):
            with self.assertRaises(prep.Refusal):
                lab.inspect_plan(plan_data(action), True)

    def test_existing_state_cannot_recreate(self):
        with self.assertRaises(prep.Refusal):
            lab.inspect_plan(plan_data(["create"]), False)
        counts = lab.inspect_plan(plan_data(["no-op"]), False)
        self.assertEqual(len(lab.ADDRESSES), counts["no-op"])

    def test_incomplete_and_unexpected_plan_rejected(self):
        data = plan_data(["create"])
        data["resource_changes"].pop()
        with self.assertRaises(prep.Refusal):
            lab.inspect_plan(data, True)
        data = plan_data(["create"])
        data["resource_changes"][0]["address"] = "aws_instance.unrelated"
        with self.assertRaises(prep.Refusal):
            lab.inspect_plan(data, True)
        data = plan_data(["create"])
        data["complete"] = False
        with self.assertRaises(prep.Refusal):
            lab.inspect_plan(data, True)

    def test_persisted_inputs_require_same_identity_and_valid_values(self):
        self.assertEqual(VALUES, lab.validate_inputs(CONFIG, VALUES))
        for key, value in (("expected_account_id", "000000000000"), ("region", "sa-east-1"),
                           ("bucket_suffix", "wrong"), ("ami_id", "ami-invalid"),
                           ("availability_zone", "us-west-2a")):
            with self.assertRaises(prep.Refusal):
                lab.validate_inputs(CONFIG, {**VALUES, key: value})

    def test_missing_state_after_apply_is_not_new_lab(self):
        lab.write_json(self.directory / "inputs.json", VALUES)
        (self.directory / "applied-once").write_text("attempted")
        with patch.object(prep.Config, "directory", new_callable=PropertyMock, return_value=self.directory), \
                patch.object(lab, "check_initial_collisions") as collisions, self.assertRaises(prep.Refusal):
            lab.initial_inputs(CONFIG, self.args, None, self.state)
        collisions.assert_not_called()

    def test_initial_inputs_are_stable(self):
        with patch.object(prep.Config, "directory", new_callable=PropertyMock, return_value=self.directory), \
                patch.object(lab, "check_initial_collisions"), patch.object(lab, "check_ami_and_zone"):
            first = lab.initial_inputs(CONFIG, self.args, None, self.state)
            second = lab.initial_inputs(CONFIG, self.args, None, self.state)
            self.assertEqual(first, second)
            self.args.ami = "ami-1123456789abcdef0"
            with self.assertRaises(prep.Refusal):
                lab.initial_inputs(CONFIG, self.args, None, self.state)

    def test_rejects_existing_table_at_initial_preflight(self):
        with self.assertRaises(prep.Refusal):
            lab.check_initial_collisions(lambda *a, **k: {"TableNames": [CONFIG.table("products")]}, CONFIG)

    def test_ami_size_and_instance_offering(self):
        def aws(service, op, **params):
            if op == "describe-images":
                return {"Images": [{"ImageId": VALUES["ami_id"], "Architecture": "arm64",
                                    "State": "available", "RootDeviceType": "ebs",
                                    "Name": "al2023-ami-2023.10-test-arm64",
                                    "RootDeviceName": "/dev/xvda",
                                    "BlockDeviceMappings": [{"DeviceName": "/dev/xvda",
                                                             "Ebs": {"VolumeSize": size}}]}]}
            return {"InstanceTypeOfferings": [{"InstanceType": "t4g.small", "Location": VALUES["availability_zone"]}]}
        size = 8
        lab.check_ami_and_zone(aws, VALUES)
        size = 9
        with self.assertRaises(prep.Refusal):
            lab.check_ami_and_zone(aws, VALUES)

    def test_fingerprint_rejects_unexpected_auto_variables(self):
        infra = self.root / "infra"
        infra.mkdir()
        for name in lab.TF_FILES | {".terraform.lock.hcl"}:
            (infra / name).write_text(name)
        with patch.object(lab, "INFRA", infra), patch.object(lab, "git", side_effect=["", "a"*40, ""]):
            self.assertEqual("a"*40, lab.configuration_fingerprint()["commit"])
            (infra / "bad.auto.tfvars").write_text("region = \"wrong\"")
            with self.assertRaises(prep.Refusal):
                lab.configuration_fingerprint()

    def test_saved_plan_has_hashes_and_never_applies(self):
        lab.write_json(self.directory / "inputs.json", VALUES)
        fingerprint = {"commit": "a"*40, "files": {"main.tf": "b"*64}}
        calls = []

        def fake_tf(*args, **kwargs):
            calls.append(args)
            if args[0] == "plan":
                out = next(str(arg).split("=", 1)[1] for arg in args if str(arg).startswith("-out="))
                path = Path(out)
                path.write_bytes(b"synthetic-plan")
                path.chmod(0o600)
            if args[0] == "show":
                return "reviewed synthetic plan"
            return ""

        with patch.object(prep.Config, "directory", new_callable=PropertyMock, return_value=self.directory), \
                patch.object(lab, "initialize_directory", return_value=self.directory), \
                patch.object(prep, "lifecycle_lock", return_value=contextlib.nullcontext(self.state)), \
                patch.object(lab, "configuration_fingerprint", return_value=fingerprint), \
                patch.object(prep, "Aws"), patch.object(lab, "check_identity"), \
                patch.object(lab, "initial_inputs", return_value=VALUES), \
                patch.object(lab, "tf", side_effect=fake_tf), \
                patch.object(lab, "tf_json", return_value=plan_data(["create"])), \
                patch.object(lab, "INFRA", self.root), contextlib.redirect_stdout(io.StringIO()):
            lab.plan(CONFIG, self.args)
        manifest_path = next((self.directory / "plans").glob("*/manifest.json"))
        manifest = lab.load_json(manifest_path)
        self.assertEqual(fingerprint, manifest["fingerprint"])
        self.assertEqual(lab.sha(manifest_path.parent / "review.tfplan"), manifest["plan_sha256"])
        self.assertEqual(lab.sha(self.directory / "inputs.json"), manifest["input_sha256"])
        self.assertIsNone(manifest["state_sha256"])
        self.assertEqual(["fmt", "init", "validate", "plan", "show"], [call[0] for call in calls])

    def test_status_without_state_does_not_claim_cloud_absence(self):
        with patch.object(prep.Config, "directory", new_callable=PropertyMock, return_value=self.root / "missing"), \
                patch.object(prep, "Aws") as aws, contextlib.redirect_stdout(io.StringIO()) as out:
            lab.status(CONFIG)
        aws.assert_not_called()
        self.assertIn("cloud absence not verified", out.getvalue())


if __name__ == "__main__":
    unittest.main()
