"""Offline lifecycle and isolation tests; never contacts AWS."""
import datetime as dt
import json
import os
from pathlib import Path
from subprocess import CompletedProcess, CalledProcessError
import tempfile
import unittest
from unittest.mock import patch

from managed import ManagedSession, MANAGED_STRATEGIES, REGION, ENDPOINT, TABLES, clean_env


class ManagedSessionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.session = ManagedSession("lab-role", "123456789012", self.root)

    def test_account_and_profile_required(self):
        for profile, account in [("", "123456789012"), ("role", "wrong")]:
            with self.assertRaises(ValueError):
                ManagedSession(profile, account, self.root)

    def test_no_create_without_verified_identity(self):
        with patch.object(self.session, "ddb") as ddb:
            with self.assertRaises(RuntimeError):
                self.session.create()
            ddb.assert_not_called()

    def test_unique_table_names_and_java_arguments(self):
        other = ManagedSession("lab-role", "123456789012", self.root)
        names = {self.session.table(name) for name in TABLES}
        self.assertEqual(len(names), 4)
        self.assertTrue(names.isdisjoint(other.states))
        self.assertTrue(all(name.startswith(self.session.prefix + "-") for name in names))
        self.assertIn("--lab.dynamodb.table-name=" + self.session.table("PaymentLabCharges"),
                      self.session.java_args(8081))
        self.assertIn("--lab.dynamodb.provider-table-name=" + self.session.table("PaymentLabProviderCharges"),
                      self.session.java_args(8082))
        self.assertEqual(sum(map(len, MANAGED_STRATEGIES.values())) * 3, 18)

    @patch.dict(os.environ, {"AWS_ACCESS_KEY_ID": "ambient", "AWS_ENDPOINT_URL": "wrong",
                             "AWS_PROFILE": "other", "JAVA_TOOL_OPTIONS": "-Dwrong=true"})
    def test_environment_isolation(self):
        env = clean_env()
        for key in ("AWS_ACCESS_KEY_ID", "AWS_ENDPOINT_URL", "AWS_PROFILE", "JAVA_TOOL_OPTIONS"):
            self.assertNotIn(key, env)
        self.assertEqual(env["AWS_REGION"], REGION)

    @patch("managed.call")
    def test_account_mismatch_refuses_create(self, call):
        creds = {"AccessKeyId": "FAKE", "SecretAccessKey": "FAKE",
                 "SessionToken": "FAKE", "Expiration": (dt.datetime.now(dt.timezone.utc)
                                                           + dt.timedelta(hours=1)).isoformat()}
        call.side_effect = [
            CompletedProcess([], 0, stdout=json.dumps(creds)),
            CompletedProcess([], 0, stdout=json.dumps({"Account": "000000000000"})),
        ]
        with self.assertRaisesRegex(RuntimeError, "account mismatch"):
            self.session.authenticate()
        self.assertFalse(self.session.account_verified)
        self.assertEqual(len(call.call_args_list), 2)
        with self.assertRaises(RuntimeError):
            self.session.create()
        self.session.cleanup()

    @patch("managed.call")
    def test_create_and_cleanup_only_own_tables(self, call):
        call.return_value = CompletedProcess([], 0, stdout="{}")
        self.session.account_verified = True
        self.session.create()
        self.assertEqual(set(self.session.states.values()), {"created"})
        self.session.cleanup()
        self.assertEqual(set(self.session.states.values()), {"deleted"})
        args = [item.args[0] for item in call.call_args_list]
        for command in args:
            self.assertIn(ENDPOINT, command)
            self.assertIn(command[command.index("--table-name") + 1], self.session.states)
        self.assertEqual(sum("delete-table" in command for command in args), 4)

    @patch("managed.call")
    def test_ambiguous_create_is_not_deleted(self, call):
        self.session.account_verified = True
        call.side_effect = [CompletedProcess([], 0, stdout="{}"),
                            CompletedProcess([], 0, stdout="{}"), CalledProcessError(1, ["aws"])]
        with self.assertRaises(CalledProcessError):
            self.session.create()
        call.reset_mock(side_effect=True)
        call.return_value = CompletedProcess([], 0, stdout="{}")
        with self.assertRaisesRegex(RuntimeError, "Cleanup not verified"):
            self.session.cleanup()
        self.assertEqual(list(self.session.states.values()).count("deleted"), 1)
        self.assertEqual(list(self.session.states.values()).count("create-unconfirmed"), 1)
        deletes = [args.args[0] for args in call.call_args_list if "delete-table" in args.args[0]]
        self.assertEqual(len(deletes), 1)
        self.assertNotIn("FAKE", (self.root / "managed-tables.json").read_text())


if __name__ == "__main__":
    unittest.main()
