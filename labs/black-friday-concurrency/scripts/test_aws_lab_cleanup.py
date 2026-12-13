"""Offline destruction and recovery tests; no live AWS calls."""
import argparse
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch, PropertyMock

import aws_lab as lab
import aws_lab_cleanup as clean
import aws_lab_deploy as deploy
import prepare_aws_experiment as prep
from test_aws_lab import CONFIG, VALUES
from test_aws_lab_deploy import IDS, BUCKET, PLAN_ID

TABLE = 'aws_dynamodb_table.lab["products"]'
RESOURCE = {"id": CONFIG.table("products"), "arn": CONFIG.arn("products")}
BUCKET_RESOURCE = {"id": BUCKET, "bucket": BUCKET}


def state_data(resources):
    return {"format_version": "1.0", "values": {"root_module": {
        "resources": [{"address": name, "mode": "managed", "values": value}
                      for name, value in resources.items()]}}}


def destroy_data(resources):
    return {"format_version": "1.2", "complete": True, "errored": False,
            "variables": {k: {"value": v} for k, v in VALUES.items()},
            "resource_changes": [{"address": name, "mode": "managed",
                                  "change": {"actions": ["delete"], "before": value}}
                                 for name, value in resources.items()]}


class CleanupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name)
        self.state = self.directory / "terraform.tfstate"
        self.state.write_text("synthetic state")
        self.state.chmod(0o600)
        self.patch_dir = patch.object(prep.Config, "directory", new_callable=PropertyMock,
                                      return_value=self.directory)
        self.patch_dir.start()
        self.addCleanup(self.patch_dir.stop)
        lab.write_json(self.directory/"inputs.json", VALUES)
        self.resources = {TABLE: RESOURCE, "aws_s3_bucket.assets": BUCKET_RESOURCE}
        self.records = clean.identity_from_state(CONFIG, self.resources, VALUES)
        self.args = argparse.Namespace(confirm=CONFIG.confirmation, writers_stopped=True,
            evidence_backed_up=True, accept_data_loss=True, recovery=False, stop=False, ack_matrix=False,
            plan_id=PLAN_ID, approve_sha256="a"*64, approve_manifest_sha256="b"*64)

    def test_partial_state_exact_identity(self):
        self.assertEqual(self.resources, clean.state_resources(state_data(self.resources)))
        self.assertEqual(["products"], self.records["tables"])
        self.assertEqual(BUCKET, self.records["bucket"])

    def test_foreign_resource_rejected(self):
        with self.assertRaises(prep.Refusal):
            clean.state_resources(state_data({"aws_instance.foreign": {"id": IDS[0]}}))
        with self.assertRaises(prep.Refusal):
            clean.identity_from_state(CONFIG, {TABLE: {"id": "Products", "arn": CONFIG.arn("products")}}, VALUES)
        with self.assertRaises(prep.Refusal):
            clean.identity_from_state(CONFIG, {"aws_s3_bucket.assets":
                {"id": "other-bucket", "bucket": "other-bucket"}}, VALUES)

    def test_foreign_volume_binding_rejected(self):
        resource = {"id": IDS[0], "tags": {"Name": CONFIG.name+"-app-01"},
                    "root_block_device": [{"volume_id": "vol-0123456789abcdef0",
                                           "delete_on_termination": False}]}
        with self.assertRaises(prep.Refusal):
            clean.identity_from_state(CONFIG, {'aws_instance.app["app-01"]': resource}, VALUES)

    def test_explicit_data_loss_and_evidence_ack_before_lock(self):
        self.args.accept_data_loss = False
        with patch.object(prep, "lifecycle_lock") as lock, self.assertRaises(prep.Refusal):
            clean.destroy(CONFIG, self.args)
        lock.assert_not_called()
        self.args.accept_data_loss = True
        self.args.evidence_backed_up = False
        with patch.object(prep, "lifecycle_lock") as lock, self.assertRaises(prep.Refusal):
            clean.destroy_plan(CONFIG, self.args)
        lock.assert_not_called()

    def test_plan_must_delete_exact_state_subset(self):
        data = destroy_data(self.resources)
        self.assertEqual(2, clean.validate_destroy_plan(data, self.resources, VALUES))
        data["resource_changes"][0]["change"]["actions"] = ["delete", "create"]
        with self.assertRaises(prep.Refusal):
            clean.validate_destroy_plan(data, self.resources, VALUES)
        data = destroy_data(self.resources)
        data["resource_changes"].pop()
        with self.assertRaises(prep.Refusal):
            clean.validate_destroy_plan(data, self.resources, VALUES)

    def test_plan_rejects_drift_or_other_id(self):
        data = destroy_data(self.resources)
        data["resource_drift"] = [{"address": TABLE}]
        with self.assertRaises(prep.Refusal):
            clean.validate_destroy_plan(data, self.resources, VALUES)
        data = destroy_data(self.resources)
        data["resource_changes"][0]["change"]["before"] = {"id": "wrong"}
        with self.assertRaises(prep.Refusal):
            clean.validate_destroy_plan(data, self.resources, VALUES)

    def test_bucket_keys_allow_only_known_assets(self):
        def cloud(config, service, op, **kwargs):
            self.assertEqual(BUCKET, kwargs["Bucket"])
            self.assertEqual(CONFIG.account, kwargs["ExpectedBucketOwner"])
            return {
                "get-bucket-tagging": {"TagSet": [{"Key": k, "Value": v}
                                                for k,v in CONFIG.tags(BUCKET).items()]},
                "get-bucket-location": {"LocationConstraint": None},
                "get-bucket-versioning": version,
                "list-multipart-uploads": {},
                "list-objects-v2": {"Contents": [{"Key": k} for k in keys]},
            }[op]
        version, keys = {}, ["images/headphones.webp"]
        with patch.object(deploy, "cloud", side_effect=cloud):
            self.assertEqual(keys, clean.bucket_keys(CONFIG, BUCKET))
            keys.append("unrelated.txt")
            with self.assertRaises(prep.Refusal):
                clean.bucket_keys(CONFIG, BUCKET)
            keys.pop()
            version["Status"] = "Enabled"
            with self.assertRaises(prep.Refusal):
                clean.bucket_keys(CONFIG, BUCKET)

    def test_changed_bucket_inventory_prevents_deletion(self):
        with patch.object(clean, "bucket_keys", return_value=["images/mouse.webp"]), \
                patch.object(deploy, "cloud") as cloud, self.assertRaises(prep.Refusal):
            clean.empty_bucket(CONFIG, BUCKET, ["images/headphones.webp"])
        cloud.assert_not_called()

    def test_delete_objects_errors_not_success(self):
        keys = ["images/headphones.webp"]
        with patch.object(clean, "bucket_keys", return_value=keys), \
                patch.object(deploy, "cloud", return_value={"Errors": [{"Key": keys[0]}]}), \
                self.assertRaises(prep.Refusal):
            clean.empty_bucket(CONFIG, BUCKET, keys)

    def test_delete_objects_exact_list_and_owner(self):
        keys = ["images/headphones.webp"]
        with patch.object(clean, "bucket_keys", side_effect=[keys, []]), \
                patch.object(deploy, "cloud", return_value={"Deleted": [{"Key": keys[0]}]}) as cloud:
            clean.empty_bucket(CONFIG, BUCKET, keys)
        self.assertEqual(CONFIG.account, cloud.call_args.kwargs["ExpectedBucketOwner"])
        self.assertEqual([{"Key": keys[0]}], cloud.call_args.kwargs["Delete"]["Objects"])

    def test_manifest_rejects_changed_plan_hash(self):
        target = self.directory/"destroy-plans"/PLAN_ID
        target.parent.mkdir(mode=0o700)
        target.mkdir(mode=0o700)
        file = target/"review.tfplan"
        file.write_bytes(b"reviewed plan")
        file.chmod(0o600)
        fingerprint = {"commit": "a"*40}
        manifest = {"identity": CONFIG.confirmation, "fingerprint": fingerprint,
                    "state_sha256": lab.sha(self.state), "inputs_sha256": lab.sha(self.directory/"inputs.json"),
                    "plan_sha256": lab.sha(file), "records": self.records, "keys": [], "markers": {}, "count": 2}
        lab.write_json(target/"manifest.json", manifest)
        self.args.approve_sha256 = lab.sha(file)
        self.args.approve_manifest_sha256 = lab.sha(target/"manifest.json")
        with patch.object(lab, "configuration_fingerprint", return_value=fingerprint), \
                patch.object(lab, "tf_json", side_effect=lambda *a: state_data(self.resources)
                             if a[-1] == self.state else destroy_data(self.resources)):
            self.assertEqual(file, clean.verify_destroy(CONFIG, self.state, self.args)[0])
            file.write_bytes(b"changed")
            with self.assertRaises(prep.Refusal):
                clean.verify_destroy(CONFIG, self.state, self.args)

    def test_destroy_failure_keeps_marker_backup(self):
        file = self.directory/"review.tfplan"
        manifest = {"keys": ["images/headphones.webp"]}
        with patch.object(prep, "lifecycle_lock", return_value=contextlib.nullcontext(self.state)), \
                patch.object(prep, "verify_local_ports"), patch.object(prep, "Aws"), \
                patch.object(lab, "check_identity"), patch.object(clean, "verify_destroy",
                        return_value=(file, manifest, self.records)), \
                patch.object(clean, "verify_live", return_value=manifest["keys"]), \
                patch.object(clean, "empty_bucket", side_effect=prep.Refusal("failed")) as empty, \
                patch.object(lab, "tf") as tf, self.assertRaises(prep.Refusal):
            clean.destroy(CONFIG, self.args)
        empty.assert_called_once()
        self.assertEqual(["init"], [call.args[0] for call in tf.call_args_list])
        self.assertTrue((self.directory/"lifecycle-in-progress").exists())
        self.assertEqual(2, len(list((self.directory/"backups").glob("*.tfstate"))))

    def test_destroy_success_applies_reviewed_plan_and_verifies_absence(self):
        file = self.directory/"review.tfplan"
        manifest = {"keys": []}
        with patch.object(prep, "lifecycle_lock", return_value=contextlib.nullcontext(self.state)), \
                patch.object(prep, "verify_local_ports"), patch.object(prep, "Aws"), \
                patch.object(lab, "check_identity"), patch.object(clean, "verify_destroy",
                        return_value=(file, manifest, self.records)), \
                patch.object(clean, "verify_live", return_value=[]), patch.object(clean, "empty_bucket"), \
                patch.object(lab, "tf") as tf, patch.object(lab, "tf_json", return_value=state_data({})), \
                patch.object(clean, "absence") as absence, contextlib.redirect_stdout(io.StringIO()):
            clean.destroy(CONFIG, self.args)
        self.assertEqual(["init", "apply"], [call.args[0] for call in tf.call_args_list])
        self.assertEqual(file, tf.call_args_list[-1].args[-1])
        absence.assert_called_once()
        self.assertFalse((self.directory/"lifecycle-in-progress").exists())
        self.assertTrue((self.directory/"destroyed.json").is_file())
        self.assertTrue(self.state.exists())

    def test_recovery_inspection_does_not_clear_marker(self):
        lab.write_json(self.directory/"lifecycle-in-progress", {"operation": "deploy"})
        with patch.object(prep, "lifecycle_lock", return_value=contextlib.nullcontext(self.state)), \
                patch.object(prep, "Aws"), patch.object(lab, "check_identity"), \
                patch.object(lab, "tf_json", return_value=state_data(self.resources)), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            clean.recover(CONFIG, self.args)
        self.assertIn("resources=2", out.getvalue())
        self.assertTrue((self.directory/"lifecycle-in-progress").exists())

    def test_matrix_ack_refuses_lifecycle_failure(self):
        self.args.ack_matrix = True
        lab.write_json(self.directory/"lifecycle-in-progress", {"operation": "deploy"})
        with patch.object(prep, "lifecycle_lock", return_value=contextlib.nullcontext(self.state)), \
                patch.object(prep, "Aws"), patch.object(lab, "check_identity"), \
                patch.object(prep, "verify_local_ports"), \
                patch.object(lab, "tf_json", return_value=state_data(self.resources)), \
                contextlib.redirect_stdout(io.StringIO()), self.assertRaises(prep.Refusal):
            clean.recover(CONFIG, self.args)
        self.assertTrue((self.directory/"lifecycle-in-progress").exists())

    def test_matrix_ack_preserves_snapshot_and_marker_without_reset(self):
        self.args.ack_matrix = True
        marker = self.directory/"matrix-in-progress"
        marker.write_text("prior evidence")
        marker.chmod(0o600)
        resources = {a: {"id": a} for a in lab.ADDRESSES}
        with patch.object(prep, "lifecycle_lock", return_value=contextlib.nullcontext(self.state)), \
                patch.object(prep, "Aws"), patch.object(lab, "check_identity"), \
                patch.object(prep, "verify_local_ports"), \
                patch.object(lab, "tf_json", return_value=state_data(resources)), \
                patch.object(clean, "identity_from_state", return_value=self.records), \
                patch.object(clean, "verify_live"), patch.object(prep, "snapshot", return_value=({"stock": 1}, [])), \
                patch.object(prep, "reset") as reset, contextlib.redirect_stdout(io.StringIO()):
            clean.recover(CONFIG, self.args)
        self.assertFalse(marker.exists())
        reset.assert_not_called()
        record = lab.load_json(next((self.directory/"recovery").glob("matrix-*.json")))
        self.assertEqual("prior evidence", record["marker"])
        self.assertEqual([{"stock": 1}, []], record["snapshot"])

    def test_cleanup_cli_disabled(self):
        with patch.dict("os.environ", {"AWS_LAB_LIVE_CONFIRM": ""}), \
                patch.object(prep.Config, "from_env", return_value=CONFIG), \
                patch("sys.argv", ["aws_lab.py", "recover", "--confirm", CONFIG.confirmation]), \
                patch.object(clean, "recover") as recover, contextlib.redirect_stderr(io.StringIO()) as error:
            self.assertEqual(1, lab.main())
        recover.assert_not_called()
        self.assertIn("disabled", error.getvalue())


if __name__ == "__main__":
    unittest.main()
