#!/usr/bin/env python3
"""Controlled payment experiments; managed AWS is explicit opt-in. Requires built JARs, Python 3 and AWS CLI v2."""
import argparse
import concurrent.futures
import csv
import datetime as dt
import http.client
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
import uuid
from managed import ManagedSession, MANAGED_STRATEGIES, ENDPOINT as MANAGED_ENDPOINT

ROOT = Path(__file__).resolve().parents[1]
API_JAR = ROOT / "payment-api/target/payment-api-0.0.1-SNAPSHOT.jar"
PROVIDER_JAR = ROOT / "payment-provider/target/payment-provider-0.0.1-SNAPSHOT.jar"
API_PORT, PROVIDER_PORT = 8081, 8082
AMOUNT = 4990
DDB_ENDPOINT = "http://127.0.0.1:8001"
MANAGED = None
STRATEGIES = {
    "naive": ["E01", "E02", "E03"],
    "check-then-act": ["E01", "E02", "E03"],
    "atomic": ["E01", "E02", "E03", "E04", "E05"],
    "external-unprotected": ["E06", "E07", "E08"],
    "external-protected": ["E06", "E07", "E08"],
}


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def command(*args, **kwargs):
    return subprocess.run(args, check=True, text=True, capture_output=True, **kwargs)


def request(port, method, path, key=None, amount=AMOUNT, fault=None, timeout=12):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    headers, body = {}, None
    if key is not None:
        headers = {"Idempotency-Key": key, "Content-Type": "application/json"}
        body = json.dumps({"amountMinor": amount, "currency": "USD"})
    if fault:
        headers["X-Lab-Fault"] = fault
    start = time.monotonic()
    try:
        connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        raw = response.read().decode("utf-8", errors="replace")
        try:
            payload = json.loads(raw) if raw else None
        except json.JSONDecodeError:
            payload = raw
        return {"status": response.status, "location": response.getheader("Location"),
                "body": payload, "elapsed_ms": round((time.monotonic()-start)*1000, 2)}
    except (OSError, http.client.HTTPException) as error:
        return {"status": None, "transport_error": type(error).__name__,
                "elapsed_ms": round((time.monotonic()-start)*1000, 2)}
    finally:
        connection.close()


def pay(key, amount=AMOUNT, fault=None, timeout=12):
    return request(API_PORT, "POST", "/api/payments", key, amount, fault, timeout)


def ddb(*args):
    if MANAGED:
        return MANAGED.ddb(*args)
    # Ignore ambient AWS profiles and credentials. Never use a managed endpoint.
    env = os.environ.copy()
    for name in ["AWS_PROFILE", "AWS_DEFAULT_PROFILE", "AWS_SESSION_TOKEN",
                 "AWS_SECURITY_TOKEN", "AWS_WEB_IDENTITY_TOKEN_FILE", "AWS_ROLE_ARN"]:
        env.pop(name, None)
    env.update(AWS_ACCESS_KEY_ID="local", AWS_SECRET_ACCESS_KEY="local",
               AWS_DEFAULT_REGION="us-east-1", AWS_EC2_METADATA_DISABLED="true",
               AWS_PAGER="", AWS_CLI_AUTO_PROMPT="off", AWS_MAX_ATTEMPTS="2")
    result = command("aws", "--endpoint-url", DDB_ENDPOINT, "--region", "us-east-1",
                     "--output", "json", "--no-cli-pager", "dynamodb", *args, env=env, timeout=20)
    return json.loads(result.stdout)


def table_name(logical):
    return MANAGED.table(logical) if MANAGED else logical


def rows(table, field, key):
    data = ddb("scan", "--table-name", table_name(table), "--consistent-read",
               "--filter-expression", "#key = :key",
               "--expression-attribute-names", json.dumps({"#key": field}),
               "--expression-attribute-values", json.dumps({":key": {"S": key}}))
    return [{name: value.get("S", int(value["N"]) if "N" in value else None)
             for name, value in item.items()} for item in data["Items"]]


def intent(key):
    data = ddb("get-item", "--table-name", table_name("PaymentLabExternalIntents"), "--consistent-read",
               "--key", json.dumps({"intentKey": {"S": key}}))
    return {name: value.get("S") for name, value in data.get("Item", {}).items()}


def provider_calls(log, keys):
    markers = {"PAYMENT_LAB_PROVIDER_CALL " + key for key in keys}
    return sum(line.strip() in markers for line in log.read_text(errors="replace").splitlines())


def is_listening(port):
    with socket.socket() as sock:
        sock.settimeout(0.2)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def start(jar, port, path, log, strategy=None):
    require(jar.is_file(), f"Missing built JAR: {jar}")
    deadline = time.monotonic() + 5
    while is_listening(port) and time.monotonic() < deadline:
        time.sleep(.1)
    require(not is_listening(port), f"Port {port} is occupied; refusing to use or stop an unknown process")
    env = MANAGED.env.copy() if MANAGED else os.environ.copy()
    env["LAB_FAULTS_ENABLED"] = "true"
    env["SPRING_PROFILES_ACTIVE"] = "local"
    if strategy:
        env["LAB_PAYMENT_STRATEGY"] = strategy
    java_args = MANAGED.java_args(port) if MANAGED else []
    if MANAGED and strategy:
        java_args.append("--lab.payment.strategy=" + strategy)
    with log.open("a") as handle:
        process = subprocess.Popen(["java", "-jar", str(jar), *java_args], cwd=ROOT, env=env,
                                   stdout=handle, stderr=subprocess.STDOUT)
    try:
        until = time.monotonic() + 40
        while time.monotonic() < until:
            require(process.poll() is None, f"Child exited: inspect {log}")
            probe = request(port, "GET", path, timeout=.5)
            if probe["status"] == 200:
                if strategy:
                    require(probe["body"]["strategy"] == strategy and probe["body"]["faultsEnabled"],
                            "API strategy/fault configuration mismatch")
                return process
            time.sleep(.2)
        raise RuntimeError(f"Child did not become ready: {log}")
    except BaseException:
        stop(process)
        raise


def stop(process):
    if process is None or process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def wait_marker(log, marker, process):
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        require(process.poll() is None, "API died before reaching the confirmed-charge pause")
        if marker in log.read_text(errors="replace").splitlines():
            return
        time.sleep(.05)
    raise RuntimeError("API did not reach the confirmed-charge pause")


def snapshot(keys, external):
    local = [r for key in keys for r in rows("PaymentLabCharges", "intentKey", key)]
    remote = [r for key in keys for r in rows("PaymentLabProviderCharges", "operationId", key)] if external else []
    return {"local_records": local, "provider_records": remote,
            "local_count": len(local), "provider_count": len(remote),
            "local_total_minor": sum(r["amountMinor"] for r in local),
            "provider_total_minor": sum(r["amountMinor"] for r in remote)}


def run_case(api, strategy, scenario, repetition, api_log, provider_log):
    key = str(uuid.uuid4())
    keys, responses = [key], []
    external = strategy.startswith("external-")
    before, crash = None, None
    try:
        if scenario in ("E01", "E04", "E05"):
            responses.append(pay(key))
            if scenario == "E05":
                keys.append(str(uuid.uuid4()))
            responses.append(pay(keys[-1], amount=9990 if scenario == "E04" else AMOUNT))
        elif scenario == "E02":
            responses.append(pay(key, fault="after-local-commit", timeout=2))
            require(responses[0].get("transport_error") == "TimeoutError",
                    f"Client did not time out after commit: {responses[0]}")
            before = snapshot(keys, False)
            require(before["local_count"] == 1, "Commit was not observed before retry")
            responses.append(pay(key))
        elif scenario == "E03":
            race_fault = None if strategy == "naive" else "race-after-lookup"
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
                futures = [executor.submit(pay, key, AMOUNT, race_fault, 15) for _ in range(2)]
                responses = [future.result(timeout=20) for future in futures]
        elif scenario in ("E06", "E07"):
            fault = "before-provider-charge" if scenario == "E06" else "after-provider-charge"
            responses.append(pay(key, fault=fault))
            before = snapshot(keys, True)
            before["intent"] = intent(key)
            require(before["local_count"] == 0 and before["intent"].get("state") == "PENDING"
                    and before["provider_count"] == (0 if scenario == "E06" else 1),
                    "Unexpected state before retry")
            responses.append(pay(key))
        elif scenario == "E08":
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(pay, key, AMOUNT, "pause-before-local-confirmation", 25)
                wait_marker(api_log, "PAYMENT_LAB_PAUSED_BEFORE_CONFIRMATION " + key, api)
                old_pid = api.pid
                api.kill()  # only the dedicated subprocess started by this runner
                exit_code = api.wait(timeout=5)
                responses.append(future.result(timeout=5))
            before = snapshot(keys, True)
            before["intent"] = intent(key)
            require(before["local_count"] == 0 and before["provider_count"] == 1
                    and before["intent"].get("state") == "PENDING",
                    "Unexpected state after killing API and before restart")
            api = start(API_JAR, API_PORT, "/api/lab/info", api_log, strategy)
            crash = {"old_pid": old_pid, "new_pid": api.pid, "exit_code": exit_code}
            require(exit_code != 0 and crash["old_pid"] != crash["new_pid"], "Restart not verified")
            require(intent(key).get("providerKey") == before["intent"].get("providerKey"),
                    "Persisted provider identity changed on restart")
            responses.append(pay(key))
        else:
            raise RuntimeError(f"Unknown experiment {scenario}")

        after = snapshot(keys, external)
        if external:
            after["intent"] = intent(key)
        calls = provider_calls(provider_log, keys) if external else 0
        expected = (2 if strategy == "naive" or strategy == "check-then-act" and scenario == "E03"
                    or strategy == "external-unprotected" and scenario in ("E07", "E08")
                    or scenario == "E05" else 1)
        effects = after["provider_count"] if external else after["local_count"]
        actual_total = after["provider_total_minor"] if external else after["local_total_minor"]
        duplicates = max(0, effects - len(keys))
        expected_statuses = [201, 422] if scenario == "E04" else (
            [None, 201] if scenario in ("E02", "E08") else
            [503, 201] if scenario in ("E06", "E07") else [201, 201])
        row = {"strategy": strategy, "scenario": scenario, "repetition": repetition,
               "intent_keys": keys, "responses": responses, "before_retry": before, "after": after,
               "restart": crash, "provider_calls": calls, "expected_effects": expected,
               "effective_charges": effects, "duplicate_charges": duplicates,
               "effective_total_minor": actual_total}
        checks = [
            effects == expected,
            actual_total == expected * AMOUNT,
            [r["status"] for r in responses] == expected_statuses,
            after["local_count"] == (1 if external else expected),
        ]
        if external:
            checks += [calls == 2, after["intent"].get("state") == "SUCCEEDED",
                       before["intent"].get("providerKey") == after["intent"].get("providerKey")]
        if scenario == "E08":
            checks += [crash is not None and responses[0].get("transport_error") is not None]
        if scenario in ("E01", "E03") and expected == 1:
            checks += [responses[0]["location"] == responses[1]["location"]]
        row["matches_expected"] = all(checks)
        return row, api
    except BaseException:
        # If the case restarted the API, it owns that new child too.
        stop(api)
        raise


def save(out, meta, results):
    (out / "results.json").write_text(json.dumps({"environment": meta, "cases": results},
                                                  indent=2) + "\n")
    with (out / "summary.csv").open("w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["strategy", "scenario", "repetitions", "charges_per_run",
                         "duplicate_charges_total", "provider_calls_total", "matched"])
        for strategy, scenarios in STRATEGIES.items():
            for scenario in scenarios:
                cases = [r for r in results if r["strategy"] == strategy and r["scenario"] == scenario]
                if not cases:
                    continue
                writer.writerow([strategy, scenario, len(cases),
                                 "|".join(str(r["effective_charges"]) for r in cases),
                                 sum(r["duplicate_charges"] for r in cases),
                                 sum(r["provider_calls"] for r in cases),
                                 sum(r["matches_expected"] for r in cases)])


def main():
    global MANAGED, STRATEGIES
    parser = argparse.ArgumentParser()
    parser.add_argument("--repetitions", type=int, default=3, choices=range(1, 11))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--provider-log", type=Path,
                        help="Reuse the CI-owned provider JVM with its log; otherwise start a dedicated child.")
    parser.add_argument("--managed-profile", help="Explicit AWS CLI role profile (us-east-1 only)")
    parser.add_argument("--expected-account", help="Expected 12-digit AWS account")
    parser.add_argument("--confirm-managed", action="store_true",
                        help="Authorize creation and deletion of four billable disposable tables")
    args = parser.parse_args()
    managed_requested = bool(args.managed_profile or args.expected_account or args.confirm_managed)
    if managed_requested and not (args.managed_profile and args.expected_account and args.confirm_managed):
        parser.error("Managed mode requires profile, expected account and explicit confirmation")
    if managed_requested and args.provider_log:
        parser.error("Managed mode may not reuse any existing provider process")
    if managed_requested and args.repetitions > 3:
        parser.error("Managed mode caps repetitions at three per selected combination")
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    api_log = out / "payment-api.log"
    provider_log = args.provider_log.resolve() if args.provider_log else out / "provider.log"
    require(shutil.which("aws"), "AWS CLI v2 required")
    require(API_JAR.is_file() and (PROVIDER_JAR.is_file() or args.provider_log), "Build both executable JARs first")
    if managed_requested:
        require(not is_listening(API_PORT) and not is_listening(PROVIDER_PORT), "Managed run requires both ports free")
        MANAGED = ManagedSession(args.managed_profile, args.expected_account, out)
        STRATEGIES = MANAGED_STRATEGIES
    meta = {"started_at_utc": now(), "tested_commit": command("git", "rev-parse", "HEAD", cwd=ROOT).stdout.strip(),
            "github_run_id": os.environ.get("GITHUB_RUN_ID"),
            "java": command("java", "-version").stderr.strip(),
            "aws_cli": command("aws", "--version").stdout.strip(),
            "python": sys.version, "dynamodb": "Amazon DynamoDB (managed)" if MANAGED else "DynamoDB Local 3.3.1",
            "endpoint": MANAGED_ENDPOINT if MANAGED else DDB_ENDPOINT, "repetitions": args.repetitions}
    results = []
    api = provider = None
    try:
        if MANAGED:
            MANAGED.manifest()
            MANAGED.authenticate()
            MANAGED.create()
        else:
            tables = set(ddb("list-tables")["TableNames"])
            require({"PaymentLabCharges", "PaymentLabIntents", "PaymentLabExternalIntents",
                     "PaymentLabProviderCharges"} <= tables, "Initialize lab tables first")
        if args.provider_log:
            require(provider_log.is_file(), "CI provider log is missing")
            require(request(PROVIDER_PORT, "GET", "/internal/health")["status"] == 200,
                    "CI provider not healthy")
        else:
            provider = start(PROVIDER_JAR, PROVIDER_PORT, "/internal/health", provider_log)
        for strategy, scenarios in STRATEGIES.items():
            api = start(API_JAR, API_PORT, "/api/lab/info", api_log, strategy)
            for scenario in scenarios:
                for repetition in range(1, args.repetitions + 1):
                    row, api = run_case(api, strategy, scenario, repetition, api_log, provider_log)
                    results.append(row)
                    save(out, meta, results)
                    print(f"{strategy} {scenario} rep={repetition} effects={row['effective_charges']} "
                          f"local={row['after']['local_count']} provider={row['after']['provider_count']} "
                          f"calls={row['provider_calls']} matched={row['matches_expected']}", flush=True)
                    require(row["matches_expected"], f"Unexpected outcome: {strategy} {scenario} rep={repetition}")
            stop(api)
            api = None
    finally:
        try:
            stop(api)
            stop(provider)
            if args.provider_log and provider_log.is_file():
                shutil.copyfile(provider_log, out / "provider.log")
            meta["completed_at_utc"] = now()
            save(out, meta, results)
        finally:
            if MANAGED:
                MANAGED.cleanup()
    print((out / "summary.csv").read_text(), flush=True)
    print(f"Verified {len(results)} controlled cases; all matched expected outcomes.", flush=True)


if __name__ == "__main__":
    main()
