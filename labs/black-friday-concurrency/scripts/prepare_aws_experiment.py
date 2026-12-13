#!/usr/bin/env python3
"""Managed-only fixture administration. Never targets DynamoDB Local."""
import argparse
import contextlib
import fcntl
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import uuid
from dataclasses import dataclass

REGION = "us-east-1"
PRODUCT = "headphone-001"
COLLISION = "experiment-collision-headphone-001"
COLLISION_TIME = "2026-01-01T00:00:00Z"
CATALOG = (
    (PRODUCT, "Headphones", 1),
    ("smartwatch-001", "Smartwatch", 15),
    ("keyboard-001", "Mechanical Keyboard", 20),
    ("mouse-001", "Wireless Mouse", 30),
)
TAGS = {
    "Project": "black-friday-experiment", "Application": "drop",
    "Environment": "lab", "ManagedBy": "terraform", "Temporary": "true",
    "Repository": "cloud-builders-hub", "Purpose": "educational",
}
ENDPOINTS = {service: f"https://{service}.{REGION}.amazonaws.com"
             for service in ("sts", "ec2", "dynamodb")}


class Refusal(RuntimeError):
    """A safety check failed; do not proceed automatically."""


def require(condition, message):
    if not condition:
        raise Refusal(message)


def s(value):
    return {"S": value}


def n(value):
    return {"N": str(value)}


def fixture():
    return {"orderId": s(COLLISION), "productId": s(PRODUCT), "createdAt": s(COLLISION_TIME)}


@dataclass(frozen=True)
class Config:
    account: str
    name: str
    profile: str
    owner: str

    @classmethod
    def from_env(cls, values):
        account = values.get("AWS_LAB_EXPECTED_ACCOUNT_ID", "")
        name = values.get("AWS_LAB_NAME", "")
        profile = values.get("AWS_LAB_PROFILE", "")
        owner = values.get("AWS_LAB_OWNER", "")
        require(re.fullmatch(r"[0-9]{12}", account), "Explicit AWS account required")
        require(values.get("AWS_LAB_REGION") == REGION, "Explicit us-east-1 region required")
        require(re.fullmatch(r"[a-z][a-z0-9-]{1,29}", name) and not name.endswith("-"),
                "Invalid dedicated lab name")
        require(re.fullmatch(r"[A-Za-z0-9_.@+-]{1,128}", profile), "Explicit operator profile required")
        require(re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", owner), "Explicit lab owner tag required")
        return cls(account, name, profile, owner)

    @property
    def confirmation(self):
        return f"{self.account}:{REGION}:{self.name}"

    @property
    def directory(self):
        return Path.home() / ".aws-lab" / self.account / REGION / self.name

    def table(self, kind):
        return f"{self.name}-{kind}"

    def arn(self, kind):
        return f"arn:aws:dynamodb:{REGION}:{self.account}:table/{self.table(kind)}"

    def tags(self, resource_name):
        return {**TAGS, "Owner": self.owner, "Name": resource_name}


def private_path(path, directory=False):
    info = path.lstat()
    require((stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode))
            and info.st_uid == os.getuid() and not info.st_mode & 0o077,
            "State directory/file must be private, owned by the operator and not a symlink")


@contextlib.contextmanager
def lifecycle_lock(config, allow_missing=False, shared=False):
    directory = config.directory
    # Do not create an empty state directory or silently select another lab.
    for path in (directory.parents[2], directory.parents[1], directory.parent, directory):
        private_path(path, directory=True)
    state = directory / "terraform.tfstate"
    if not allow_missing or os.path.lexists(state):
        private_path(state)
    fd = os.open(directory / "lifecycle.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        private_path(directory / "lifecycle.lock")
        try:
            fcntl.flock(fd, (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise Refusal("Another lifecycle operation is active") from exc
        yield state
    finally:
        os.close(fd)


def clean_environment():
    # Preserve the operator's configured profile/SSO files but remove ambient
    # AWS credentials, endpoint overrides and Terraform CLI injection variables.
    env = {key: value for key, value in os.environ.items()
           if not key.startswith(("AWS_", "TF_"))}
    env.update(AWS_IGNORE_CONFIGURED_ENDPOINT_URLS="true", AWS_MAX_ATTEMPTS="1",
               AWS_EC2_METADATA_DISABLED="true", AWS_PAGER="", AWS_CLI_AUTO_PROMPT="off",
               TF_IN_AUTOMATION="1", TF_INPUT="0", TF_WORKSPACE="default")
    return env


def require_live_confirmation(config, values):
    require(values.get("AWS_LAB_LIVE_CONFIRM") == config.confirmation,
            "Live CLI is disabled without exact AWS_LAB_LIVE_CONFIRM; review IAM, cost and authorization first")


def distinct_principals(operator, app, config):
    identities = [client("sts", "get-caller-identity") for client in (operator, app)]
    for identity in identities:
        require(identity.get("Account") == config.account and
                isinstance(identity.get("Arn"), str) and not identity["Arn"].endswith(":root"),
                "Both identities must be non-root and in the expected account")
        require(isinstance(identity.get("UserId"), str) and bool(identity["UserId"]),
                "Missing STS principal ID")
    # Assumed-role sessions share the same unique role ID before the colon.
    require(identities[0]["UserId"].split(":", 1)[0] != identities[1]["UserId"].split(":", 1)[0],
            "Operator and application must be different IAM principals")


def command_json(args, timeout=60):
    # Never print the complete Terraform JSON, command arguments or AWS stderr:
    # these can contain private state or credential-provider diagnostics.
    result = subprocess.run(args, env=clean_environment(), capture_output=True,
                            text=True, timeout=timeout, check=False)
    require(result.returncode == 0, f"{args[0]} command failed (exit {result.returncode}); reconcile before retry")
    result_json = json.loads(result.stdout)
    require(isinstance(result_json, dict), "Expected a JSON object")
    return result_json


class Aws:
    def __init__(self, config):
        self.config = config

    def __call__(self, service, operation, **parameters):
        args = ["aws", "--profile", self.config.profile, "--region", REGION,
                "--endpoint-url", ENDPOINTS[service], "--no-cli-pager",
                "--no-cli-auto-prompt", "--cli-connect-timeout", "5", "--cli-read-timeout", "15",
                "--output", "json", service, operation]
        # One service page at a time; the callers explicitly follow keys/tokens.
        if operation in ("scan", "list-tags-of-resource"):
            args.append("--no-paginate")
        if parameters:
            args += ["--cli-input-json", json.dumps(parameters, separators=(",", ":"))]
        return command_json(args)


def read_inventory(config, state):
    root = Path(__file__).resolve().parent.parent / "infrastructure"
    data = command_json(["terraform", f"-chdir={root}", "show", "-json", str(state)])
    return validate_inventory(config, data)


def validate_inventory(config, data):
    require(str(data.get("format_version", "")).split(".")[0] == "1", "Unknown Terraform JSON format")
    values = data["values"]
    outputs = {key: item["value"] for key, item in values["outputs"].items()}
    require(outputs.get("account_id") == config.account and outputs.get("region") == REGION
            and outputs.get("lab_name") == config.name, "Terraform state identity mismatch")
    root = values["root_module"]
    require(not root.get("child_modules"), "Expected one root lab configuration")
    managed = [r for r in root.get("resources", []) if r.get("mode") == "managed"]
    tables = [r["values"] for r in managed if r["type"] == "aws_dynamodb_table"]
    require(len(tables) == 2, "Expected exactly two managed lab tables")
    for kind in ("products", "orders"):
        require(outputs.get(f"{kind}_table_name") == config.table(kind), "Table output mismatch")
        require(sum(t.get("name") == config.table(kind) and t.get("arn") == config.arn(kind)
                    for t in tables) == 1, "Table missing from Terraform resource inventory")
    instances = [r["values"]["id"] for r in managed if r["type"] == "aws_instance"]
    require(len(instances) == 2 and len(set(instances)) == 2
            and all(re.fullmatch(r"i-[0-9a-f]{8,17}", item) for item in instances),
            "Expected two distinct managed EC2 instances")
    require(isinstance(outputs.get("instance_ids"), list)
            and sorted(outputs["instance_ids"]) == sorted(instances), "Instance output mismatch")
    return sorted(instances)


def verify_tags(actual, expected):
    require(isinstance(actual, list), "Missing resource tags")
    tags = {item["Key"]: item["Value"] for item in actual}
    require(len(tags) == len(actual) and all(tags.get(key) == value for key, value in expected.items()),
            "Resource ownership tags mismatch")


def verify_table(aws, config, kind, key):
    table = aws("dynamodb", "describe-table", TableName=config.table(kind))["Table"]
    require(table.get("TableArn") == config.arn(kind) and table.get("TableName") == config.table(kind)
            and table.get("TableStatus") == "ACTIVE"
            and table.get("BillingModeSummary", {}).get("BillingMode") == "PAY_PER_REQUEST"
            and table.get("KeySchema") == [{"AttributeName": key, "KeyType": "HASH"}]
            and table.get("AttributeDefinitions") == [{"AttributeName": key, "AttributeType": "S"}]
            and not table.get("GlobalSecondaryIndexes") and not table.get("LocalSecondaryIndexes")
            and not table.get("Replicas") and not table.get("StreamSpecification", {}).get("StreamEnabled"),
            "Managed table identity/schema mismatch")
    tags, token = [], None
    for _ in range(20):
        params = {"ResourceArn": config.arn(kind)}
        if token:
            params["NextToken"] = token
        page = aws("dynamodb", "list-tags-of-resource", **params)
        tags.extend(page.get("Tags", []))
        token = page.get("NextToken")
        if not token:
            verify_tags(tags, config.tags(config.table(kind)))
            return
    raise Refusal("Too many tag pages")


def verify_identity(aws, config):
    require(aws("sts", "get-caller-identity").get("Account") == config.account,
            "Operator account mismatch")
    verify_table(aws, config, "products", "productId")
    verify_table(aws, config, "orders", "orderId")


def verify_stopped_instances(aws, config, ids):
    response = aws("ec2", "describe-instances", InstanceIds=ids)
    require(all(reservation.get("OwnerId") == config.account for reservation in response["Reservations"]),
            "Unexpected EC2 reservation owner")
    instances = [instance for reservation in response["Reservations"]
                 for instance in reservation["Instances"]]
    require(sorted(instance["InstanceId"] for instance in instances) == sorted(ids),
            "Unexpected EC2 inventory")
    names = set()
    for instance in instances:
        require(instance.get("State", {}).get("Name") == "stopped",
                "Both EC2 instances must be stopped before resetting experiment data")
        name = next((tag["Value"] for tag in instance.get("Tags", []) if tag["Key"] == "Name"), "")
        verify_tags(instance.get("Tags"), config.tags(name))
        names.add(name)
    require(names == {f"{config.name}-app-01", f"{config.name}-app-02"}, "Unexpected EC2 names")


def verify_local_ports():
    result = subprocess.run(["ss", "-H", "-ltn", "( sport = :8080 or sport = :8081 )"],
                            capture_output=True, text=True, timeout=10, check=False)
    require(result.returncode == 0 and not result.stdout.strip(), "Local app ports must be free")


def get_item(aws, table, key):
    return aws("dynamodb", "get-item", TableName=table, Key=key, ConsistentRead=True,
               ReturnConsumedCapacity="TOTAL").get("Item")


def read_product(aws, config, product_id, name):
    item = get_item(aws, config.table("products"), {"productId": s(product_id)})
    if item is not None:
        require(item.get("productId") == s(product_id) and item.get("name") == s(name)
                and isinstance(item.get("stock"), dict)
                and re.fullmatch(r"0|[1-9][0-9]{0,9}", item["stock"].get("N", "")),
                "Unexpected seed product schema or stock")
    return item


def read_orders(aws, config):
    orders = []
    cursor = None
    for _ in range(100):
        params = {"TableName": config.table("orders"), "ConsistentRead": True,
                  "Limit": 25, "FilterExpression": "productId = :product",
                  "ExpressionAttributeValues": {":product": s(PRODUCT)}}
        if cursor:
            params["ExclusiveStartKey"] = cursor
        page = aws("dynamodb", "scan", **params)
        orders.extend(page.get("Items", []))
        require(len(orders) <= 98, "Too many fixture orders; refuse automatic reset")
        cursor = page.get("LastEvaluatedKey")
        if not cursor:
            ids = set()
            for order in orders:
                identifier = order.get("orderId", {}).get("S", "")
                require(re.fullmatch(r"[A-Za-z0-9._-]{1,128}", identifier)
                        and identifier not in ids and order.get("productId") == s(PRODUCT)
                        and isinstance(order.get("createdAt", {}).get("S"), str)
                        and bool(order["createdAt"]["S"]), "Unexpected or duplicate fixture order")
                ids.add(identifier)
            return sorted(orders, key=lambda order: order["orderId"]["S"])
    raise Refusal("Too many scan pages; inspect the lab manually")


def transact(aws, actions):
    require(0 < len(actions) <= 100, "Fixture transaction size outside safe bounds")
    # One immutable token, one invocation; do not retry an ambiguous outcome.
    aws("dynamodb", "transact-write-items", TransactItems=actions,
        ClientRequestToken=str(uuid.uuid4()), ReturnConsumedCapacity="TOTAL")


def seed(aws, config):
    actions = []
    for product_id, name, stock in CATALOG:
        if read_product(aws, config, product_id, name) is None:
            actions.append({"Put": {"TableName": config.table("products"),
                                    "Item": {"productId": s(product_id), "name": s(name), "stock": n(stock)},
                                    "ConditionExpression": "attribute_not_exists(productId)"}})
    if actions:
        transact(aws, actions)
    for product_id, name, _ in CATALOG:
        require(read_product(aws, config, product_id, name) is not None, "Seed verification failed")
    print(f"SEED_VERIFIED inserted={len(actions)} existing_inventory_preserved=true")


def snapshot(aws, config):
    item = read_product(aws, config, PRODUCT, "Headphones")
    require(item is not None, "Missing seed product; initialize the catalog first")
    return item, read_orders(aws, config)


def reset(aws, config, scenario):
    require(scenario in ("A", "B", "C"), "Unknown scenario")
    stock = 10 if scenario == "B" else 1
    item, orders = snapshot(aws, config)
    reserved = get_item(aws, config.table("orders"), {"orderId": s(COLLISION)})
    require(reserved is None or reserved == fixture(), "Reserved fixture ID has unexpected contents")
    require((reserved is not None) == any(order["orderId"] == s(COLLISION) for order in orders),
            "Collision fixture changed during preflight")
    actions = [{"Update": {
        "TableName": config.table("products"), "Key": {"productId": s(PRODUCT)},
        "UpdateExpression": "SET #stock = :new",
        "ConditionExpression": "attribute_exists(productId) AND #stock = :old AND #name = :name",
        "ExpressionAttributeNames": {"#stock": "stock", "#name": "name"},
        "ExpressionAttributeValues": {":new": n(stock), ":old": item["stock"], ":name": item["name"]}}}]
    for order in orders:
        if scenario == "C" and order["orderId"] == s(COLLISION):
            continue
        actions.append({"Delete": {
            "TableName": config.table("orders"), "Key": {"orderId": order["orderId"]},
            "ConditionExpression": "productId = :product AND createdAt = :created",
            "ExpressionAttributeValues": {":product": s(PRODUCT), ":created": order["createdAt"]}}})
    if scenario == "C" and reserved is None:
        actions.append({"Put": {"TableName": config.table("orders"), "Item": fixture(),
                                "ConditionExpression": "attribute_not_exists(orderId)"}})
    transact(aws, actions)
    after, final_orders = snapshot(aws, config)
    require(after["stock"] == n(stock) and final_orders == ([fixture()] if scenario == "C" else []),
            "Reset verification failed; stop and reconcile before another run")
    print(f"SCENARIO_VERIFIED scenario={scenario} stock={stock} baseline_orders={len(final_orders)}")


def execute(args, config):
    mutation = args.command != "inspect"
    if mutation:
        require(args.confirm == config.confirmation and args.writers_stopped,
                "Exact account:region:lab confirmation and writer-stop acknowledgment required")
    with lifecycle_lock(config) as state:
        if mutation:
            require(not any(os.path.lexists(config.directory / name) for name in
                            ("matrix-in-progress", "lifecycle-in-progress")),
                    "Previous matrix or lifecycle operation requires manual reconciliation before mutation")
        ids = read_inventory(config, state)
        aws = Aws(config)
        verify_identity(aws, config)
        if mutation:
            verify_local_ports()
            if args.command != "seed":
                verify_stopped_instances(aws, config, ids)
        if args.command == "inspect":
            item, orders = snapshot(aws, config)
            print(json.dumps({"product": item, "orders": orders}, indent=2))
        elif args.command == "seed":
            seed(aws, config)
        else:
            reset(aws, config, args.command)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("inspect", "seed", "A", "B", "C"))
    parser.add_argument("--confirm")
    parser.add_argument("--writers-stopped", action="store_true")
    args = parser.parse_args()
    try:
        config = Config.from_env(os.environ)
        require_live_confirmation(config, os.environ)
        execute(args, config)
    except (Refusal, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        # Unexpected schema/command failures must not be treated as empty data.
        print(f"MANAGED_PREPARATION_FAILED: {exc if isinstance(exc, Refusal) else type(exc).__name__}; "
              "no automatic retry; inspect state before further mutations", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
