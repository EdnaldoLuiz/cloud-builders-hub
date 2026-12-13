"""Offline reviewed-deploy/SSM tests. No real AWS or Terraform calls."""
import argparse
import base64
import contextlib
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch, PropertyMock

import aws_lab as lab
import aws_lab_deploy as deploy
import prepare_aws_experiment as prep
from test_aws_lab import CONFIG, VALUES, plan_data

IDS = ["i-0123456789abcdef0", "i-1123456789abcdef0"]
PLAN_ID = "20261212T220000Z-0123456789ab"
COMMAND = "12345678-1234-1234-1234-123456789abc"
BUCKET = "drop-lab-assets-0123456789abcdef"


class DeploymentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.directory = self.root / "state"
        self.directory.mkdir(mode=0o700)
        self.state = self.directory / "terraform.tfstate"
        self.patch_dir = patch.object(prep.Config, "directory", new_callable=PropertyMock,
                                      return_value=self.directory)
        self.patch_dir.start()
        self.addCleanup(self.patch_dir.stop)
        self.target = self.directory / "plans" / PLAN_ID
        self.target.parent.mkdir(mode=0o700)
        self.target.mkdir(mode=0o700)
        self.file = self.target / "review.tfplan"
        self.file.write_bytes(b"synthetic reviewed plan")
        self.file.chmod(0o600)
        self.inputs = self.directory / "inputs.json"
        lab.write_json(self.inputs, VALUES)
        self.fingerprint = {"commit": "a"*40, "files": {"main.tf": "b"*64}}
        self.data = plan_data(["create"])
        self.data["variables"] = {k: {"value": v} for k, v in VALUES.items()}
        self.manifest = {"identity": CONFIG.confirmation, "fingerprint": self.fingerprint,
                         "input_sha256": lab.sha(self.inputs), "state_sha256": None,
                         "plan_sha256": lab.sha(self.file),
                         "counts": lab.inspect_plan(self.data, True)}
        self.manifest_path = self.target / "manifest.json"
        lab.write_json(self.manifest_path, self.manifest)
        self.args = argparse.Namespace(confirm=CONFIG.confirmation, plan_id=PLAN_ID,
                                       approve_sha256=lab.sha(self.file))

    def verify(self):
        with patch.object(lab, "configuration_fingerprint", return_value=self.fingerprint), \
                patch.object(lab, "tf_json", return_value=self.data):
            return deploy.verified_plan(CONFIG, self.state, self.args.plan_id, self.args.approve_sha256)

    def test_reviewed_plan_matches(self):
        self.assertEqual((self.file, VALUES, "a"*40), self.verify())

    def test_wrong_approval_hash_or_changed_plan_refused(self):
        approved = self.args.approve_sha256
        self.args.approve_sha256 = "b"*64
        with self.assertRaises(prep.Refusal):
            self.verify()
        self.args.approve_sha256 = approved
        self.file.write_bytes(b"changed")
        with self.assertRaises(prep.Refusal):
            self.verify()

    def test_changed_inputs_state_or_checkout_refused(self):
        lab.write_json(self.inputs, {**VALUES, "bucket_suffix": "f"*16})
        with self.assertRaises(prep.Refusal):
            self.verify()
        lab.write_json(self.inputs, VALUES)
        self.state.write_text("unexpected state")
        self.state.chmod(0o600)
        with self.assertRaises(prep.Refusal):
            self.verify()
        self.state.unlink()
        self.fingerprint = {"commit": "c"*40}
        with self.assertRaises(prep.Refusal):
            self.verify()

    def test_plan_variable_mismatch_refused(self):
        self.data["variables"]["lab_name"]["value"] = "other-lab"
        with self.assertRaises(prep.Refusal):
            self.verify()

    def test_previous_apply_attempt_refused(self):
        lab.write_json(self.directory / "applied-once", {"attempt": True})
        with self.assertRaises(prep.Refusal):
            self.verify()

    def test_traversal_plan_id_refused(self):
        self.args.plan_id = "../../outside"
        with self.assertRaises(prep.Refusal):
            self.verify()

    def test_build_archives_from_repository_root(self):
        # Exercise real git archive and tar in a disposable repository, while
        # replacing the Java version check and Maven build with local fixtures.
        repo = self.root / "repo"
        source = repo / "labs" / "black-friday-concurrency"
        images = source / "src/main/resources/static/images"
        images.mkdir(parents=True)
        (source / "mvnw").write_text("fixture wrapper")
        (images / "headphones.webp").write_bytes(b"fixture image")
        (repo / "outside.txt").write_text("not part of lab")
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        subprocess.run(["git", "add", "."], cwd=repo, check=True)
        subprocess.run(["git", "-c", "user.name=Fixture", "-c",
                        "user.email=fixture@example.invalid", "-c", "commit.gpgsign=false",
                        "commit", "-qm", "fixture"], cwd=repo, check=True)
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo,
                                         text=True).strip()
        real_output = subprocess.check_output
        real_run = subprocess.run

        def output(args, **kwargs):
            if args == ["java", "-version"]:
                return 'openjdk version "25.0.1"'
            return real_output(args, **kwargs)

        def run(args, **kwargs):
            if args[0] == "./mvnw":
                extracted = kwargs["cwd"]
                self.assertEqual("fixture wrapper", (extracted / "mvnw").read_text())
                self.assertFalse((extracted.parents[1] / "outside.txt").exists())
                target = extracted / "target"
                target.mkdir()
                (target / "black-friday-concurrency-0.0.1-SNAPSHOT.jar").write_bytes(b"jar")
                return subprocess.CompletedProcess(args, 0)
            return real_run(args, **kwargs)

        with patch.object(lab, "ROOT", source), \
                patch.object(deploy.subprocess, "check_output", side_effect=output), \
                patch.object(deploy.subprocess, "run", side_effect=run):
            jar, assets = deploy.build(CONFIG, commit, self.directory)
        self.assertEqual(b"jar", jar.read_bytes())
        self.assertEqual(b"fixture image", (assets / "headphones.webp").read_bytes())

    def test_upload_checks_expected_owner_conditional_and_hash(self):
        file = self.root / "app.jar"
        file.write_bytes(b"artifact")
        digest = hashlib.sha256(b"artifact").digest()
        checksum = base64.b64encode(digest).decode()
        with patch.object(prep, "command_json", return_value={"ChecksumSHA256": checksum}) as cmd:
            self.assertEqual(digest.hex(), deploy.upload(CONFIG, BUCKET, "artifacts/test.jar", file, "application/java-archive"))
        args = cmd.call_args.args[0]
        self.assertEqual(CONFIG.account, args[args.index("--expected-bucket-owner")+1])
        self.assertEqual("*", args[args.index("--if-none-match")+1])
        self.assertEqual(checksum, args[args.index("--checksum-sha256")+1])
        with patch.object(prep, "command_json", return_value={"ChecksumSHA256": "bad"}):
            with self.assertRaises(prep.Refusal):
                deploy.upload(CONFIG, BUCKET, "artifacts/test.jar", file, "application/java-archive")

    def test_unversioned_bucket_empty_response_is_not_failed_call(self):
        result = subprocess.CompletedProcess([], 0, stdout="", stderr="")
        with patch.object(deploy.subprocess, "run", return_value=result):
            self.assertEqual({}, deploy.cloud(CONFIG, "s3api", "get-bucket-versioning"))
        result.returncode = 254
        with patch.object(deploy.subprocess, "run", return_value=result), self.assertRaises(prep.Refusal):
            deploy.cloud(CONFIG, "s3api", "get-bucket-versioning")

    def test_ssm_waits_for_both_and_records_command_id(self):
        ready = [{"CommandId": COMMAND, "InstanceId": instance, "Status": "Success",
                  "CommandPlugins": [{"Status": "Success", "ResponseCode": 0, "Output": "ready"}]}
                 for instance in IDS]
        with patch.object(deploy, "cloud", side_effect=[
                {"Command": {"CommandId": COMMAND}}, {"CommandInvocations": ready[:1]},
                {"CommandInvocations": ready}]) as cloud, patch.object(deploy.time, "sleep"), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(dict.fromkeys(IDS, "ready"), deploy.send_shell(CONFIG, IDS, "test"))
        self.assertEqual(1, sum(call.args[2] == "send-command" for call in cloud.call_args_list))
        self.assertEqual(IDS, cloud.call_args_list[0].kwargs["InstanceIds"])
        self.assertEqual(COMMAND, lab.load_json(self.directory / "last-ssm-command.json")["command_id"])

    def test_ssm_failed_invocation_does_not_retry_send(self):
        with patch.object(deploy, "cloud", side_effect=[
                {"Command": {"CommandId": COMMAND}},
                {"CommandInvocations": [{"CommandId": COMMAND, "InstanceId": IDS[0], "Status": "Failed"}]}]) as cloud, \
                contextlib.redirect_stdout(io.StringIO()), self.assertRaises(prep.Refusal):
            deploy.send_shell(CONFIG, IDS, "test")
        self.assertEqual(2, cloud.call_count)

    def test_bootstrap_uses_root_owned_artifact_and_unprivileged_service(self):
        command = deploy.bootstrap_command(CONFIG, BUCKET, "artifacts/"+"a"*40+"/"+"b"*64+".jar", "b"*64)
        self.assertIn("User=drop-app", command)
        self.assertIn("sha256sum -c", command)
        self.assertIn("--server.address=127.0.0.1", command)
        self.assertIn("java-25-amazon-corretto-headless", command)
        self.assertIn("LAB_PURCHASE_STRATEGY=transactional", command)
        self.assertNotIn("POST", command)

    def test_failed_apply_preserves_state_backup_and_markers(self):
        calls = []

        def tf(*args, **kwargs):
            calls.append(args)
            if args[0] == "apply":
                self.state.write_text("partial state")
                self.state.chmod(0o600)
                raise prep.Refusal("simulated apply failure")

        with patch.object(prep, "lifecycle_lock", return_value=contextlib.nullcontext(self.state)), \
                patch.object(prep, "Aws"), patch.object(lab, "check_identity"), \
                patch.object(lab, "check_initial_collisions"), patch.object(lab, "check_ami_and_zone"), \
                patch.object(prep, "verify_local_ports"), patch.object(deploy, "verified_plan",
                        return_value=(self.file, VALUES, "a"*40)), \
                patch.object(deploy, "build", return_value=(self.root/"app.jar", self.root)), \
                patch.object(lab, "tf", side_effect=tf), self.assertRaises(prep.Refusal):
            deploy.deploy(CONFIG, self.args)
        self.assertEqual(["init", "apply"], [c[0] for c in calls])
        self.assertEqual(self.file, calls[-1][-1])
        self.assertTrue((self.directory / "lifecycle-in-progress").is_file())
        self.assertTrue((self.directory / "applied-once").is_file())
        self.assertEqual("partial state", next((self.directory/"backups").glob("*.tfstate")).read_text())

    def test_success_deploy_one_artifact_two_hosts_and_seed(self):
        jar = self.root / "app.jar"
        jar.write_bytes(b"artifact")
        digest = lab.sha(jar)
        data = {"values": {"outputs": {"assets_bucket_name": {"value": BUCKET}},
                "root_module": {"resources": [{"address": "aws_s3_bucket.assets", "values": {"bucket": BUCKET}}]}}}
        with patch.object(prep, "lifecycle_lock", return_value=contextlib.nullcontext(self.state)), \
                patch.object(prep, "Aws"), patch.object(lab, "check_identity"), \
                patch.object(lab, "check_initial_collisions"), patch.object(lab, "check_ami_and_zone"), \
                patch.object(prep, "verify_local_ports"), patch.object(deploy, "verified_plan",
                        return_value=(self.file, VALUES, "a"*40)), \
                patch.object(deploy, "build", return_value=(jar, self.root)), \
                patch.object(lab, "tf") as tf, patch.object(lab, "state_inventory", return_value=(data, IDS)), \
                patch.object(prep, "verify_identity"), patch.object(deploy, "instances"), \
                patch.object(deploy, "bucket_verify"), patch.object(deploy, "wait_online"), \
                patch.object(deploy, "upload", return_value=digest) as upload, patch.object(prep, "seed") as seed, \
                patch.object(deploy, "send_shell", return_value=dict.fromkeys(IDS, f"DROP_READY sha256={digest}")) as ssm, \
                contextlib.redirect_stdout(io.StringIO()):
            deploy.deploy(CONFIG, self.args)
        self.assertEqual(5, upload.call_count)
        seed.assert_called_once()
        self.assertEqual(IDS, ssm.call_args.args[1])
        self.assertEqual(self.file, tf.call_args_list[-1].args[-1])
        self.assertFalse((self.directory/"lifecycle-in-progress").exists())
        self.assertTrue((self.directory/"applied-once").exists())
        self.assertEqual(digest, lab.load_json(self.directory/"deployment.json")["sha256"])

    def test_recovery_bootstrap_never_applies_and_retains_marker_on_failure(self):
        import aws_lab_cleanup as cleanup
        self.state.write_text("reviewed state")
        self.state.chmod(0o600)
        marker = self.directory / "lifecycle-in-progress"
        lab.write_json(marker, {"operation": "deploy", "plan_id": PLAN_ID})
        lab.write_json(self.directory / "applied-once", {"plan_id": PLAN_ID})
        args = argparse.Namespace(confirm=CONFIG.confirmation,
                                  approve_state_sha256=lab.sha(self.state))
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.object(prep, "lifecycle_lock", return_value=contextlib.nullcontext(self.state)))
            aws = stack.enter_context(patch.object(prep, "Aws")).return_value
            aws.return_value = {"Count": 0}
            for module, name, result in [
                (lab, "check_identity", None), (lab, "configuration_fingerprint", self.fingerprint),
                (cleanup, "private_inputs", VALUES), (lab, "state_inventory", ({}, IDS)),
                (cleanup, "state_resources", {}), (cleanup, "identity_from_state", {}),
                (cleanup, "verify_live", []), (prep, "verify_identity", None),
                (deploy, "instances", None), (deploy, "managed_bucket", BUCKET),
                (deploy, "bucket_verify", None), (prep, "verify_local_ports", None),
                (deploy, "wait_online", None), (deploy, "build", (self.root/"app.jar", self.root))
            ]:
                stack.enter_context(patch.object(module, name, return_value=result))
            tf = stack.enter_context(patch.object(lab, "tf"))
            bootstrap = stack.enter_context(patch.object(deploy, "complete_bootstrap",
                                                          side_effect=prep.Refusal("fixture failure")))
            with self.assertRaises(prep.Refusal):
                deploy.recover_bootstrap(CONFIG, args)
            self.assertEqual("bootstrap-recovery", lab.load_json(marker)["operation"])
            with self.assertRaises(prep.Refusal):
                deploy.recover_bootstrap(CONFIG, args)
            bootstrap.assert_called_once()
            tf.assert_not_called()

    def test_cli_deploy_remains_disabled(self):
        with patch.dict("os.environ", {"AWS_LAB_LIVE_CONFIRM": ""}), \
                patch.object(prep.Config, "from_env", return_value=CONFIG), \
                patch("sys.argv", ["aws_lab.py", "deploy", "--confirm", CONFIG.confirmation,
                                   "--plan-id", PLAN_ID, "--approve-sha256", "a"*64]), \
                patch.object(deploy, "deploy") as action, contextlib.redirect_stderr(io.StringIO()) as error:
            self.assertEqual(1, lab.main())
        action.assert_not_called()
        self.assertIn("disabled", error.getvalue())


if __name__ == "__main__":
    unittest.main()
