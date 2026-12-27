"""Disposable managed DynamoDB session. No credentials are written to evidence."""
import datetime as dt
import json
import os
import re
import subprocess
import uuid

REGION = "us-east-1"
ENDPOINT = "https://dynamodb.us-east-1.amazonaws.com"
STS_ENDPOINT = "https://sts.us-east-1.amazonaws.com"
TABLES = {"PaymentLabCharges": "chargeId", "PaymentLabIntents": "intentKey",
          "PaymentLabExternalIntents": "intentKey", "PaymentLabProviderCharges": "chargeId"}
MANAGED_STRATEGIES = {
    "check-then-act": ["E03"],
    "atomic": ["E03"],
    "external-unprotected": ["E07", "E08"],
    "external-protected": ["E07", "E08"],
}


def clean_env():
    env = os.environ.copy()
    for name in list(env):
        if name.startswith("AWS_ENDPOINT_URL") or name in {
            "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN",
            "AWS_SECURITY_TOKEN", "AWS_PROFILE", "AWS_DEFAULT_PROFILE",
            "AWS_WEB_IDENTITY_TOKEN_FILE", "AWS_ROLE_ARN",
            "AWS_CONTAINER_CREDENTIALS_RELATIVE_URI", "AWS_CONTAINER_CREDENTIALS_FULL_URI",
            "AWS_CONTAINER_AUTHORIZATION_TOKEN", "AWS_CONTAINER_AUTHORIZATION_TOKEN_FILE",
            "AWS_CREDENTIAL_EXPIRATION", "SPRING_APPLICATION_JSON", "JAVA_TOOL_OPTIONS",
            "JDK_JAVA_OPTIONS", "_JAVA_OPTIONS",
        }:
            env.pop(name, None)
    env.update(AWS_DEFAULT_REGION=REGION, AWS_REGION=REGION,
               AWS_EC2_METADATA_DISABLED="true", AWS_PAGER="", AWS_CLI_AUTO_PROMPT="off",
               AWS_IGNORE_CONFIGURED_ENDPOINT_URLS="true", AWS_MAX_ATTEMPTS="2")
    return env


def call(args, env, timeout=60):
    return subprocess.run(["aws", *args], env=env, check=True, capture_output=True,
                          text=True, timeout=timeout)


class ManagedSession:
    def __init__(self, profile, expected_account, out):
        if not profile or not re.fullmatch(r"[0-9]{12}", expected_account or ""):
            raise ValueError("Explicit AWS profile and 12-digit expected account are required")
        self.profile, self.expected_account = profile, expected_account
        self.prefix = "PaymentIdemLab-" + uuid.uuid4().hex
        self.out = out
        self.env = clean_env()
        self.states = {self.table(name): "not-created" for name in TABLES}
        self.account_verified = False

    def table(self, name):
        if name not in TABLES:
            raise ValueError("Unexpected lab table")
        return self.prefix + "-" + name.removeprefix("PaymentLab")

    def manifest(self):
        # Deliberately exclude account IDs, credentials and profile names.
        (self.out / "managed-tables.json").write_text(json.dumps({
            "region": REGION, "prefix": self.prefix, "account_verified": self.account_verified,
            "tables": self.states,
        }, indent=2) + "\n")

    def authenticate(self):
        # Export one temporary session for STS, table lifecycle, measurements and JVMs.
        raw = call(["configure", "export-credentials", "--profile", self.profile,
                    "--format", "process"], self.env)
        creds = json.loads(raw.stdout)
        expiration = dt.datetime.fromisoformat(creds.get("Expiration", "").replace("Z", "+00:00"))
        if not creds.get("SessionToken") or expiration < dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=20):
            raise RuntimeError("Use a temporary role session with at least 20 minutes remaining")
        self.env.update(AWS_ACCESS_KEY_ID=creds["AccessKeyId"],
                        AWS_SECRET_ACCESS_KEY=creds["SecretAccessKey"],
                        AWS_SESSION_TOKEN=creds["SessionToken"])
        identity = self.cli("sts", "get-caller-identity", endpoint=STS_ENDPOINT)
        if identity["Account"] != self.expected_account:
            raise RuntimeError("AWS account mismatch; no tables created")
        self.account_verified = True
        self.manifest()

    def cli(self, service, *args, endpoint=ENDPOINT, timeout=60):
        output = call(["--region", REGION, "--endpoint-url", endpoint,
                       "--output", "json", "--no-cli-pager", service, *args],
                      self.env, timeout=timeout).stdout
        return json.loads(output) if output.strip() else {}

    def ddb(self, *args):
        return self.cli("dynamodb", *args)

    def create(self):
        if not self.account_verified:
            raise RuntimeError("Account has not been verified")
        # Never reuse or automatically delete a table if creation was not acknowledged.
        for logical, key in TABLES.items():
            name = self.table(logical)
            self.states[name] = "create-unconfirmed"
            self.manifest()
            self.ddb("create-table", "--table-name", name, "--attribute-definitions",
                     f"AttributeName={key},AttributeType=S", "--key-schema",
                     f"AttributeName={key},KeyType=HASH", "--billing-mode", "PAY_PER_REQUEST")
            self.states[name] = "created"
            self.manifest()
            self.cli("dynamodb", "wait", "table-exists", "--table-name", name, timeout=240)
            print(f"Managed table ready: {name}", flush=True)

    def cleanup(self):
        errors = []
        for name, state in self.states.items():
            if state == "create-unconfirmed":
                errors.append(name)
                continue
            if state != "created":
                continue
            try:
                self.cli("dynamodb", "wait", "table-exists", "--table-name", name, timeout=240)
                self.ddb("delete-table", "--table-name", name)
                self.states[name] = "delete-requested"
                self.manifest()
                self.cli("dynamodb", "wait", "table-not-exists", "--table-name", name, timeout=240)
                self.states[name] = "deleted"
            except (subprocess.SubprocessError, ValueError):
                errors.append(name)
            finally:
                self.manifest()
        if errors:
            raise RuntimeError("Cleanup not verified; inspect managed-tables.json for: " + ", ".join(errors))

    def java_args(self, port):
        options = ["--spring.profiles.active=managed", "--server.address=127.0.0.1",
                   f"--server.port={port}", "--lab.faults.enabled=true",
                   f"--lab.dynamodb.run-prefix={self.prefix}"]
        if port == 8081:
            options += [f"--lab.dynamodb.table-name={self.table('PaymentLabCharges')}",
                        f"--lab.dynamodb.intent-table-name={self.table('PaymentLabIntents')}",
                        f"--lab.dynamodb.external-intent-table-name={self.table('PaymentLabExternalIntents')}",
                        "--lab.provider.url=http://127.0.0.1:8082"]
        elif port == 8082:
            options.append(f"--lab.dynamodb.provider-table-name={self.table('PaymentLabProviderCharges')}")
        else:
            raise ValueError("Unexpected lab port")
        return options
