"""Offline tests: no AWS CLI, Terraform, network or real credentials."""
import copy
import contextlib
import io
import unittest
from unittest.mock import patch
import prepare_aws_experiment as p


CONFIG = p.Config("123456789012", "drop-lab", "lab-operator", "test-owner")
IDS = ["i-0123456789abcdef0", "i-1123456789abcdef0"]


def product(pid, name, stock):
    return {"productId": p.s(pid), "name": p.s(name), "stock": p.n(stock)}


def order(oid, pid=p.PRODUCT):
    return {"orderId": p.s(oid), "productId": p.s(pid), "createdAt": p.s("2026-12-12T00:00:00Z")}


def tag_list(tags):
    return [{"Key": k, "Value": v} for k, v in tags.items()]


class FakeAws:
    def __init__(self):
        self.products = {p.PRODUCT: product(p.PRODUCT, "Headphones", 0)}
        self.orders = {"a": order("a"), "other": order("other", "mouse-001")}
        self.calls = []
        self.transactions = []
        self.account = CONFIG.account
        self.wrong_table = False
        self.missing_tags = False
        self.running = False
        self.fail_transaction = False

    def __call__(self, service, operation, **params):
        self.calls.append((service, operation, copy.deepcopy(params)))
        if operation == "get-caller-identity":
            return {"Account": self.account}
        if operation == "describe-table":
            name = params["TableName"]
            kind = "products" if name.endswith("-products") else "orders"
            key = "productId" if kind == "products" else "orderId"
            return {"Table": {"TableArn": CONFIG.arn(kind) if not self.wrong_table else "wrong",
                              "TableName": name, "TableStatus": "ACTIVE",
                              "BillingModeSummary": {"BillingMode": "PAY_PER_REQUEST"},
                              "KeySchema": [{"AttributeName": key, "KeyType": "HASH"}],
                              "AttributeDefinitions": [{"AttributeName": key, "AttributeType": "S"}]}}
        if operation == "list-tags-of-resource":
            name = params["ResourceArn"].split("/")[-1]
            return {"Tags": [] if self.missing_tags else tag_list(CONFIG.tags(name))}
        if operation == "describe-instances":
            return {"Reservations": [{"OwnerId": CONFIG.account, "Instances": [
                {"InstanceId": instance, "State": {"Name": "running" if self.running else "stopped"},
                 "Tags": tag_list(CONFIG.tags(f"{CONFIG.name}-app-0{index}"))}
                for index, instance in enumerate(IDS, 1)]}]}
        if operation == "get-item":
            table = self.products if params["TableName"].endswith("-products") else self.orders
            key = next(iter(params["Key"].values()))["S"]
            return {"Item": copy.deepcopy(table[key])} if key in table else {}
        if operation == "scan":
            values = [copy.deepcopy(o) for o in self.orders.values() if o["productId"] == p.s(p.PRODUCT)]
            offset = 1 if "ExclusiveStartKey" in params else 0
            if len(values) > 1 and offset == 0:
                return {"Items": values[:1], "LastEvaluatedKey": {"orderId": values[0]["orderId"]}}
            return {"Items": values[offset:]}
        if operation == "transact-write-items":
            self.transactions.append(copy.deepcopy(params))
            if self.fail_transaction:
                raise p.Refusal("Simulated transaction failure")
            for action in params["TransactItems"]:
                operation, body = next(iter(action.items()))
                table = self.products if body["TableName"].endswith("-products") else self.orders
                if operation == "Update":
                    table[body["Key"]["productId"]["S"]]["stock"] = body["ExpressionAttributeValues"][":new"]
                elif operation == "Delete":
                    del table[body["Key"]["orderId"]["S"]]
                elif operation == "Put":
                    key = "productId" if table is self.products else "orderId"
                    table[body["Item"][key]["S"]] = copy.deepcopy(body["Item"])
                else:
                    raise AssertionError(operation)
            return {}
        raise AssertionError((service, operation))


def inventory():
    return {"format_version": "1.0", "values": {
        "outputs": {key: {"value": value} for key, value in {
            "account_id": CONFIG.account, "region": p.REGION, "lab_name": CONFIG.name,
            "products_table_name": CONFIG.table("products"), "orders_table_name": CONFIG.table("orders"),
            "instance_ids": IDS}.items()},
        "root_module": {"resources": [
            {"mode": "managed", "type": "aws_dynamodb_table",
             "values": {"name": CONFIG.table(kind), "arn": CONFIG.arn(kind)}}
            for kind in ("products", "orders")] + [
            {"mode": "managed", "type": "aws_instance", "values": {"id": instance}} for instance in IDS]}}}


class PreparationTests(unittest.TestCase):
    def setUp(self):
        self.aws = FakeAws()
        self.stdout = contextlib.redirect_stdout(io.StringIO())
        self.stdout.__enter__()
        self.addCleanup(self.stdout.__exit__, None, None, None)

    def test_explicit_configuration(self):
        values = {"AWS_LAB_EXPECTED_ACCOUNT_ID": CONFIG.account, "AWS_LAB_REGION": p.REGION,
                  "AWS_LAB_NAME": CONFIG.name, "AWS_LAB_PROFILE": CONFIG.profile, "AWS_LAB_OWNER": CONFIG.owner}
        self.assertEqual(CONFIG, p.Config.from_env(values))
        for key in values:
            incomplete = dict(values)
            del incomplete[key]
            with self.assertRaises(p.Refusal):
                p.Config.from_env(incomplete)

    def test_rejects_missing_confirmation_before_state_or_aws(self):
        args = p.argparse.Namespace(command="A", confirm="wrong", writers_stopped=True)
        with patch.object(p, "lifecycle_lock") as lock, self.assertRaises(p.Refusal):
            p.execute(args, CONFIG)
        lock.assert_not_called()

    def test_state_identity_and_resource_inventory(self):
        self.assertEqual(IDS, p.validate_inventory(CONFIG, inventory()))
        data = inventory()
        data["values"]["outputs"]["account_id"]["value"] = "000000000000"
        with self.assertRaises(p.Refusal):
            p.validate_inventory(CONFIG, data)
        data = inventory()
        data["values"]["root_module"]["resources"].pop()
        with self.assertRaises(p.Refusal):
            p.validate_inventory(CONFIG, data)

    def test_rejects_wrong_account_before_table_calls(self):
        self.aws.account = "000000000000"
        with self.assertRaises(p.Refusal):
            p.verify_identity(self.aws, CONFIG)
        self.assertEqual(["get-caller-identity"], [c[1] for c in self.aws.calls])

    def test_checks_table_identity_and_tags(self):
        p.verify_identity(self.aws, CONFIG)
        self.aws.wrong_table = True
        with self.assertRaises(p.Refusal):
            p.verify_identity(self.aws, CONFIG)
        self.aws.wrong_table = False
        self.aws.missing_tags = True
        with self.assertRaises(p.Refusal):
            p.verify_identity(self.aws, CONFIG)
        self.assertFalse(self.aws.transactions)

    def test_requires_both_ec2_stopped(self):
        p.verify_stopped_instances(self.aws, CONFIG, IDS)
        self.aws.running = True
        with self.assertRaises(p.Refusal):
            p.verify_stopped_instances(self.aws, CONFIG, IDS)

    def test_seed_only_missing_and_preserves_stock(self):
        p.seed(self.aws, CONFIG)
        self.assertEqual(4, len(self.aws.products))
        self.assertEqual(p.n(0), self.aws.products[p.PRODUCT]["stock"])
        self.assertEqual(3, len(self.aws.transactions[0]["TransactItems"]))
        p.seed(self.aws, CONFIG)
        self.assertEqual(1, len(self.aws.transactions))

    def test_reset_a_b_c_a_preserves_other_items(self):
        self.aws.products["mouse-001"] = product("mouse-001", "Wireless Mouse", 12)
        self.aws.orders["b"] = order("b")
        for scenario, stock in (("A", 1), ("B", 10), ("C", 1), ("A", 1)):
            p.reset(self.aws, CONFIG, scenario)
            self.assertEqual(p.n(stock), self.aws.products[p.PRODUCT]["stock"])
            expected = {"other", p.COLLISION} if scenario == "C" else {"other"}
            self.assertEqual(expected, set(self.aws.orders))
            self.assertEqual(p.n(12), self.aws.products["mouse-001"]["stock"])
        self.assertEqual(4, len(self.aws.transactions))
        self.assertEqual(3, len(self.aws.transactions[0]["TransactItems"]))
        self.assertTrue(all(0 < len(t["TransactItems"]) <= 100 for t in self.aws.transactions))

    def test_repeated_collision_does_not_touch_same_key_twice(self):
        p.reset(self.aws, CONFIG, "C")
        p.reset(self.aws, CONFIG, "C")
        self.assertEqual(p.fixture(), self.aws.orders[p.COLLISION])
        self.assertEqual(1, len(self.aws.transactions[-1]["TransactItems"]))

    def test_foreign_reserved_id_refuses_before_write(self):
        self.aws.orders[p.COLLISION] = order(p.COLLISION, "mouse-001")
        with self.assertRaises(p.Refusal):
            p.reset(self.aws, CONFIG, "C")
        self.assertFalse(self.aws.transactions)

    def test_missing_seed_or_invalid_order_refuses_before_write(self):
        self.aws.orders["a"]["createdAt"] = {}
        with self.assertRaises(p.Refusal):
            p.reset(self.aws, CONFIG, "A")
        self.aws.products.clear()
        with self.assertRaises(p.Refusal):
            p.reset(self.aws, CONFIG, "A")
        self.assertFalse(self.aws.transactions)

    def test_transaction_failure_not_retried(self):
        self.aws.fail_transaction = True
        with self.assertRaises(p.Refusal):
            p.reset(self.aws, CONFIG, "A")
        self.assertEqual(1, len(self.aws.transactions))
        self.assertEqual(p.n(0), self.aws.products[p.PRODUCT]["stock"])

    def test_reset_refuses_excessive_orders_before_mutating(self):
        self.aws.orders = {f"order-{index}": order(f"order-{index}") for index in range(99)}
        with self.assertRaises(p.Refusal):
            p.reset(self.aws, CONFIG, "A")
        self.assertFalse(self.aws.transactions)

    def test_running_ec2_blocks_entire_reset(self):
        self.aws.running = True
        args = p.argparse.Namespace(command="B", confirm=CONFIG.confirmation, writers_stopped=True)
        with patch.object(p, "lifecycle_lock", return_value=contextlib.nullcontext("state")), \
                patch.object(p, "read_inventory", return_value=IDS), \
                patch.object(p, "Aws", return_value=self.aws), \
                patch.object(p, "verify_local_ports"), self.assertRaises(p.Refusal):
            p.execute(args, CONFIG)
        self.assertFalse(self.aws.transactions)
        self.assertNotIn("get-item", [c[1] for c in self.aws.calls])

    def test_requires_capacity_response_for_empty_get_and_transaction(self):
        p.reset(self.aws, CONFIG, "A")
        for _, operation, params in self.aws.calls:
            if operation in ("get-item", "transact-write-items"):
                self.assertEqual("TOTAL", params["ReturnConsumedCapacity"])

    def test_cli_uses_explicit_profile_endpoint_and_no_auto_pagination(self):
        with patch.object(p, "command_json", return_value={}) as command:
            p.Aws(CONFIG)("dynamodb", "scan", TableName=CONFIG.table("orders"))
        args = command.call_args.args[0]
        self.assertEqual(CONFIG.profile, args[args.index("--profile") + 1])
        self.assertEqual(p.ENDPOINTS["dynamodb"], args[args.index("--endpoint-url") + 1])
        self.assertIn("--no-paginate", args)
        self.assertEqual({"TableName": CONFIG.table("orders")}, p.json.loads(args[-1]))

    def test_scrubs_ambient_credentials_and_cli_args(self):
        with patch.dict(p.os.environ, {"AWS_ACCESS_KEY_ID": "fake", "AWS_ENDPOINT_URL": "http://localhost",
                                       "TF_CLI_ARGS_show": "-bad"}):
            env = p.clean_environment()
        for key in ("AWS_ACCESS_KEY_ID", "AWS_ENDPOINT_URL", "TF_CLI_ARGS_show"):
            self.assertNotIn(key, env)
        self.assertEqual("1", env["AWS_MAX_ATTEMPTS"])


if __name__ == "__main__":
    unittest.main()
