#!/usr/bin/env python3
"""Managed-only matrix. Requires an authorized, provisioned, stopped lab."""
import argparse
import csv
import contextlib
from dataclasses import replace
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile

import prepare_aws_experiment as prep
import verify_aws_evidence as audit
from verify_evidence import PLANS, SUMMARY, read_rows

ROOT = Path(__file__).resolve().parent.parent


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def scenario(experiment):
    plan = PLANS[experiment]
    return "C" if plan[1] == "collision" else "B" if plan[3] == 10 else "A"


def runner_environment(config, app_profile, bucket):
    env = prep.clean_environment()
    env = {k: v for k, v in env.items()
           if not k.startswith(("LAB_", "SPRING_", "MAVEN_"))
           and k not in ("JAVA_TOOL_OPTIONS", "JDK_JAVA_OPTIONS", "_JAVA_OPTIONS")}
    env.update(LAB_AWS_RUN_CONFIRMED="true", LAB_AWS_ENABLED="true",
               LAB_AWS_NAME=config.name, LAB_AWS_REGION=prep.REGION,
               LAB_AWS_EXPECTED_ACCOUNT_ID=config.account, LAB_AWS_APP_PROFILE=app_profile,
               LAB_AWS_PRODUCTS_TABLE=config.table("products"),
               LAB_AWS_ORDERS_TABLE=config.table("orders"), LAB_AWS_ASSETS_BUCKET=bucket)
    return env


def local_prerequisites():
    dirty = subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=normal"],
                                    cwd=ROOT, text=True, timeout=15)
    prep.require(not dirty.strip(), "Use a clean checkout")
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, timeout=15).strip()
    java = subprocess.check_output(["java", "-version"], stderr=subprocess.STDOUT, text=True, timeout=15)
    prep.require(re.search(r'version "25([.+-]|")', java), "Java 25 required")
    sdk = re.search(r"<aws-sdk.version>([^<]+)</aws-sdk.version>", (ROOT / "pom.xml").read_text())
    prep.require(sdk is not None, "SDK BOM unavailable")
    return commit, sdk.group(1)


def bucket_from_state(config, state):
    data = prep.command_json(["terraform", f"-chdir={ROOT / 'infrastructure'}", "show", "-json", str(state)])
    prep.validate_inventory(config, data)
    values = data["values"]
    bucket = values["outputs"]["assets_bucket_name"]["value"]
    resources = values["root_module"]["resources"]
    prep.require(isinstance(bucket, str) and bucket.startswith(config.name + "-")
                 and re.fullmatch(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", bucket),
                 "Invalid lab bucket output")
    prep.require(sum(r["mode"] == "managed" and r["type"] == "aws_s3_bucket"
                     and r["values"].get("bucket") == bucket for r in resources) == 1,
                 "Bucket missing from managed state")
    return bucket


def verify_bucket(config, bucket):
    response = prep.command_json(["aws", "--profile", config.profile, "--region", prep.REGION,
        "--endpoint-url", "https://s3.us-east-1.amazonaws.com", "--no-cli-pager",
        "--no-cli-auto-prompt", "--cli-connect-timeout", "5", "--cli-read-timeout", "15",
        "--output", "json", "s3api", "get-bucket-tagging", "--bucket", bucket,
        "--expected-bucket-owner", config.account])
    prep.verify_tags(response["TagSet"], config.tags(bucket))


def workload(config, app_profile, bucket, directory, experiment, repetition, phase, commit):
    args = ["./mvnw", "-Dtest=ControlledInterleavingRun", "-Dlab.controlled.confirm=true",
            "-Dlab.controlled.environment=aws", f"-Dlab.controlled.experiment={experiment}",
            f"-Dlab.evidence.dir={directory}", f"-Dlab.evidence.repetition={repetition}",
            f"-Dlab.evidence.phase={phase}", f"-Dlab.evidence.commit={commit}",
            "-Djdk.httpclient.enableAllMethodRetry=false", "-Djdk.httpclient.disableRetryConnect=true", "test"]
    with (directory / "run.log").open("x", encoding="utf-8") as log:
        proc = subprocess.Popen(args, cwd=ROOT, env=runner_environment(config, app_profile, bucket),
                                stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            return proc.wait(timeout=240)
        except BaseException:
            # Do not continue after interruption. The durable recovery marker remains.
            try:
                os.killpg(proc.pid, signal.SIGTERM)
                proc.wait(timeout=10)
            except (ProcessLookupError, subprocess.TimeoutExpired):
                pass
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait(timeout=10)
            raise


def write_status(path, value):
    path.write_text(value + "\n", encoding="utf-8")


def run_matrix(config, app_profile, repetitions, confirm, writers_stopped):
    prep.require(confirm == config.confirmation and writers_stopped,
                 "Exact account:region:lab confirmation and writer-stop acknowledgment required")
    prep.require(repetitions in (1, 3), "Use one or three repetitions")
    prep.require(re.fullmatch(r"[A-Za-z0-9_.@+-]{1,128}", app_profile or "")
                 and app_profile != config.profile, "Use a separate named application profile")
    commit, sdk = local_prerequisites()
    phase = "smoke" if repetitions == 1 else "formal"
    with prep.lifecycle_lock(config) as state:
        marker = config.directory / "matrix-in-progress"
        prep.require(not os.path.lexists(marker) and not os.path.lexists(config.directory / "lifecycle-in-progress"),
                     "Previous matrix or lifecycle operation requires manual reconciliation")
        ids = prep.read_inventory(config, state)
        bucket = bucket_from_state(config, state)
        operator = prep.Aws(config)
        app = prep.Aws(replace(config, profile=app_profile))
        prep.verify_identity(operator, config)
        prep.verify_identity(app, config)
        verify_bucket(config, bucket)
        prep.verify_stopped_instances(operator, config, ids)
        prep.verify_local_ports()
        parent = ROOT / "target" / "aws-experiment-evidence"
        parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        batch = Path(tempfile.mkdtemp(prefix=f"{phase}-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-", dir=parent))
        with marker.open("x", encoding="utf-8") as stream:
            stream.write(str(batch) + "\n")
        os.chmod(marker, 0o600)
        write_status(batch / "status.txt", "IN_PROGRESS")
        (batch / "environment.txt").write_text(
            f"phase={phase}\ncommit={commit}\nrepetitions={repetitions}\nstarted_at_utc={now()}\n"
            f"environment=aws-local-jvm\nproduct={prep.PRODUCT}\nregion={prep.REGION}\n"
            f"configured_sdk_bom={sdk}\ncapacity_mode=PAY_PER_REQUEST\napp_execution=local-jvm\n",
            encoding="utf-8")
        print(f"AWS_EVIDENCE_BATCH {batch}", flush=True)
        try:
            for rep in range(1, repetitions + 1):
                for experiment in PLANS:
                    directory = batch / f"{experiment}-r{rep}"
                    directory.mkdir(mode=0o700)
                    write_status(directory / "status.txt", "IN_PROGRESS")
                    print(f"=== {experiment} repetition {rep}/{repetitions} ===", flush=True)
                    prep.verify_identity(operator, config)
                    prep.verify_stopped_instances(operator, config, ids)
                    prep.verify_local_ports()
                    # The outer lifecycle lock remains held across reset and workload.
                    with (directory / "prepare.log").open("x", encoding="utf-8") as log, contextlib.redirect_stdout(log):
                        prep.reset(operator, config, scenario(experiment))
                    rc = workload(config, app_profile, bucket, directory, experiment, rep, phase, commit)
                    rows = read_rows(directory / "summary.csv", SUMMARY)
                    prep.require(len(rows) == 1, "Missing or multiple run summaries")
                    row = rows[0]
                    prep.require(row["expected_outcome_matches"] in ("true", "false"), "Invalid hypothesis flag")
                    diverged = row["expected_outcome_matches"] == "false"
                    prep.require((rc == 0 and not diverged) or (rc != 0 and diverged),
                                 "Workload exit status and evidence disagree")
                    write_status(directory / "status.txt", "DIVERGED" if diverged else "COMPLETE")
                    audit.audit_run(directory, row, phase, commit, rep, experiment)
                    with (batch / "summary.csv").open("a", encoding="utf-8", newline="") as stream:
                        writer = csv.DictWriter(stream, fieldnames=SUMMARY)
                        if stream.tell() == 0:
                            writer.writeheader()
                        writer.writerow(row)
                    if diverged:
                        write_status(batch / "status.txt", "DIVERGED")
                        audit.audit_batch(batch)
                        print("AWS_MATRIX_DIVERGED: evidence retained; reconcile before any further reset", file=sys.stderr)
                        return 2
            write_status(batch / "status.txt", "COMPLETE")
            audit.audit_batch(batch)
            marker.unlink()
            print(f"AWS_MATRIX_COMPLETE {batch}")
            return 0
        except BaseException:
            write_status(batch / "status.txt", "FAILED")
            print("AWS_MATRIX_FAILED: evidence and recovery marker retained", file=sys.stderr)
            raise


def main():
    # Ensure SIGTERM follows the same failure/child-cleanup path as Ctrl-C.
    def interrupted(signum, frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, interrupted)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repetitions", type=int, choices=(1, 3), required=True)
    parser.add_argument("--confirm", required=True)
    parser.add_argument("--writers-stopped", action="store_true")
    args = parser.parse_args()
    try:
        config = prep.Config.from_env(os.environ)
        prep.require_live_confirmation(config, os.environ)
        prep.require(args.confirm == config.confirmation and args.writers_stopped,
                     "Exact account:region:lab confirmation and writer-stop acknowledgment required")
        app_profile = os.environ.get("AWS_LAB_APP_PROFILE")
        prep.require(re.fullmatch(r"[A-Za-z0-9_.@+-]{1,128}", app_profile or "") and app_profile != config.profile,
                     "Separate named application profile required")
        prep.distinct_principals(prep.Aws(config), prep.Aws(replace(config, profile=app_profile)), config)
        return run_matrix(config, app_profile, args.repetitions, args.confirm, args.writers_stopped)
    except KeyboardInterrupt:
        print("Managed matrix interrupted; inspect recovery marker and stop all writers", file=sys.stderr)
        return 130
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"Managed matrix refused or failed: {type(exc).__name__}; inspect private logs before retry", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
