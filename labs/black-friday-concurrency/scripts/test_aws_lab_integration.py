"""Offline integration guards; do not access AWS."""
import argparse
import contextlib
import io
import os
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

import aws_lab as lab
import aws_lab_cleanup as cleanup
import aws_lab_deploy as deploy
import aws_lab_preflight as preflight
import prepare_aws_experiment as prep
from test_aws_lab import CONFIG, VALUES
from test_aws_lab_cleanup import destroy_data
from test_aws_lab_deploy import IDS, PLAN_ID


class IntegrationTests(unittest.TestCase):
    def test_live_gate_requires_exact_account_region_lab(self):
        for values in ({}, {"AWS_LAB_LIVE_CONFIRM": "yes"},
                       {"AWS_LAB_LIVE_CONFIRM": "123456789012:sa-east-1:drop-lab"}):
            with self.assertRaises(prep.Refusal):
                prep.require_live_confirmation(CONFIG, values)
        prep.require_live_confirmation(CONFIG, {"AWS_LAB_LIVE_CONFIRM": CONFIG.confirmation})

    def test_cli_routes_reviewed_deploy_only_after_gate(self):
        argv = ["aws_lab.py", "deploy", "--confirm", CONFIG.confirmation,
                "--plan-id", PLAN_ID, "--approve-sha256", "a"*64]
        with patch.object(prep.Config, "from_env", return_value=CONFIG), patch("sys.argv", argv), \
                patch.dict(os.environ, {"AWS_LAB_LIVE_CONFIRM": CONFIG.confirmation}), \
                patch.object(deploy, "deploy") as action:
            self.assertEqual(0, lab.main())
        action.assert_called_once()

    def test_cli_routes_cleanup_only_after_gate(self):
        with patch.object(prep.Config, "from_env", return_value=CONFIG), \
                patch("sys.argv", ["aws_lab.py", "recover", "--confirm", CONFIG.confirmation]), \
                patch.dict(os.environ, {"AWS_LAB_LIVE_CONFIRM": CONFIG.confirmation}), \
                patch.object(cleanup, "recover") as action:
            self.assertEqual(0, lab.main())
        action.assert_called_once()

    def test_doctor_runs_without_account_config(self):
        with patch("sys.argv", ["aws_lab.py", "doctor"]), \
                patch.object(prep.Config, "from_env") as config, \
                patch.object(preflight, "doctor", return_value=0) as doctor:
            self.assertEqual(0, lab.main())
        config.assert_not_called()
        doctor.assert_called_once()

    def test_doctor_reports_missing_tool(self):
        with patch.object(preflight.shutil, "which", return_value=None), \
                patch.object(preflight.subprocess, "run") as run, contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(1, preflight.doctor())
        run.assert_not_called()
        self.assertIn("AWS identity, permissions and billing not checked", out.getvalue())

    def test_distinct_role_sessions_are_not_distinct_principals(self):
        def identity(user, arn):
            return lambda *a, **k: {"Account": CONFIG.account, "UserId": user,
                                    "Arn": f"arn:aws:sts::{CONFIG.account}:assumed-role/{arn}"}
        with self.assertRaises(prep.Refusal):
            prep.distinct_principals(identity("AROA123:a", "same/a"), identity("AROA123:b", "same/b"), CONFIG)
        prep.distinct_principals(identity("AROA123:a", "operator/a"), identity("AROA456:b", "app/b"), CONFIG)

    def test_default_workspace_cannot_be_overridden(self):
        with patch.dict(os.environ, {"TF_WORKSPACE": "other", "TF_CLI_ARGS_plan": "-destroy"}):
            env = prep.clean_environment()
        self.assertEqual("default", env["TF_WORKSPACE"])
        self.assertNotIn("TF_CLI_ARGS_plan", env)

    def drift_plan(self):
        addr = 'aws_instance.app["app-01"]'
        before = {"id": IDS[0], "instance_state": "running", "public_ip": "192.0.2.1",
                  "public_dns": "example.invalid", "instance_type": "t4g.small"}
        after = {**before, "instance_state": "stopped", "public_ip": "", "public_dns": ""}
        resources = {addr: before}
        data = destroy_data(resources)
        data["resource_changes"][0]["change"]["before"] = after
        data["resource_drift"] = [{"address": addr, "mode": "managed",
                                  "change": {"actions": ["update"], "before": before, "after": after}}]
        return data, resources

    def test_destroy_accepts_expected_stopped_instance_drift(self):
        data, resources = self.drift_plan()
        self.assertEqual(1, cleanup.validate_destroy_plan(data, resources, VALUES))

    def test_destroy_refuses_structural_or_identity_drift(self):
        for field, value in (("instance_type", "t4g.large"), ("id", IDS[1]), ("public_ip", "192.0.2.2")):
            data, resources = self.drift_plan()
            data["resource_drift"][0]["change"]["after"][field] = value
            with self.assertRaises(prep.Refusal):
                cleanup.validate_destroy_plan(data, resources, VALUES)


if __name__ == "__main__":
    unittest.main()
