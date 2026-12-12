"""Operate only the two verified, fully deployed lab instances."""
import json
import os
from pathlib import Path
import re
import shutil
import shlex
import signal
import subprocess
import time
from datetime import datetime, timezone

import aws_lab as lab
import aws_lab_deploy as deploy
import prepare_aws_experiment as prep

require = prep.require


def inventory(config, state):
    aws = prep.Aws(config)
    lab.check_identity(aws, config)
    data, ids = lab.state_inventory(config, state)
    prep.verify_identity(aws, config)
    values = lab.validate_inputs(config, lab.load_json(config.directory / "inputs.json"))
    bucket = deploy.managed_bucket(config, data, values)
    deploy.bucket_verify(config, bucket)
    named = deploy.instances(aws, config, ids)
    return aws, ids, bucket, named


def deployment_record(config, ids, bucket):
    record = lab.load_json(config.directory / "deployment.json")
    require(sorted(record["instance_ids"]) == sorted(ids) and record["bucket"] == bucket,
            "Deployment inventory mismatch")
    checksum, commit = record["sha256"], record["commit"]
    require(re.fullmatch(r"[0-9a-f]{64}", checksum) and re.fullmatch(r"[0-9a-f]{40}", commit),
            "Invalid artifact identity")
    require(record["artifact_key"] == f"artifacts/{commit}/{checksum}.jar"
            and record["strategy"] == "transactional", "Unexpected deployment artifact or strategy")
    return record


def ssm_online(config, ids):
    response = deploy.cloud(config, "ssm", "describe-instance-information",
                            Filters=[{"Key": "InstanceIds", "Values": ids}])
    rows = response["InstanceInformationList"]
    require(not response.get("NextToken") and len({r["InstanceId"] for r in rows}) == len(rows)
            and all(r["InstanceId"] in ids for r in rows), "Unexpected SSM inventory")
    return {r["InstanceId"] for r in rows if r["PingStatus"] == "Online"}


def no_active_sessions(config, ids):
    for instance in ids:
        response = deploy.cloud(config, "ssm", "describe-sessions", State="Active",
                                Filters=[{"key": "Target", "value": instance}])
        require(not response.get("NextToken") and not response.get("Sessions"),
                "Close all active SSM sessions before changing instance state")


def wait_state(aws, config, ids, target, allowed, seconds=300):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        named = deploy.instances(aws, config, ids)
        states = {v["State"]["Name"] for v in named.values()}
        require(states <= set(allowed), "Unexpected EC2 transition; recovery required")
        if states == {target}:
            return
        time.sleep(5)
    raise prep.Refusal("EC2 transition timed out; reconcile before retry")


def health_command(checksum, start=False):
    require(re.fullmatch(r"[0-9a-f]{64}", checksum), "Invalid artifact checksum")
    lines = [
        "set -eu",
        f"printf '%s  %s\\n' '{checksum}' /opt/drop-app/app.jar | sha256sum -c -",
        'test "$(systemctl show -p User --value drop-app.service)" = drop-app',
    ]
    if start:
        lines.append("systemctl enable --now drop-app.service")
    lines += [
        "for i in $(seq 1 40); do",
        "  if systemctl is-active --quiet drop-app.service &&",
        """     curl --noproxy '*' -fs --max-time 3 http://127.0.0.1:8080/api/lab/info | python3 -c 'import json,sys; assert json.load(sys.stdin)["strategy"] == "transactional"' &&""",
        """     curl --noproxy '*' -fs --max-time 3 http://127.0.0.1:8080/api/products | python3 -c 'import json,sys; assert {p["productId"] for p in json.load(sys.stdin)} == {"headphone-001","smartwatch-001","keyboard-001","mouse-001"}'; then""",
        f"    echo 'DROP_READY sha256={checksum}'",
        "    exit 0",
        "  fi",
        "  sleep 2",
        "done",
        "exit 1",
    ]
    # Bash pipefail is needed to avoid accepting failed HTTP requests.
    return "bash -c " + shlex.quote("set -euo pipefail\n" + "\n".join(lines))


STOP_COMMAND = """set -eu
systemctl disable --now drop-app.service
test "$(systemctl show -p ActiveState --value drop-app.service)" = inactive
test "$(systemctl show -p MainPID --value drop-app.service)" = 0
test "$(systemctl show -p UnitFileState --value drop-app.service)" = disabled
listeners=$(ss -H -ltn 'sport = :8080')
test -z "$listeners"
echo DROP_STOPPED
"""


def verify_outputs(outputs, ids, marker):
    require(set(outputs) == set(ids) and all(marker in output.splitlines()
            for output in outputs.values()), "Both instances must return the exact expected marker")


def change_state(config, args, operation):
    lab.confirm(config, args.confirm)
    require(args.writers_stopped, "Explicit writer-stop acknowledgment required")
    require(operation in ("start", "stop"), "Unsupported operation")
    with prep.lifecycle_lock(config) as state:
        lab.no_recovery_marker(config.directory)
        prep.verify_local_ports()
        aws, ids, bucket, named = inventory(config, state)
        record = deployment_record(config, ids, bucket)
        expected = "stopped" if operation == "start" else "running"
        require({v["State"]["Name"] for v in named.values()} == {expected},
                f"Both instances must be {expected}; partial state requires recovery")
        no_active_sessions(config, ids)
        if operation == "stop":
            require(ssm_online(config, ids) == set(ids), "Both SSM agents must be online before stopping")
        lab.backup_state(state, config.directory)
        marker = config.directory / "lifecycle-in-progress"
        lab.write_json(marker, {"operation": operation, "instance_ids": ids,
                                "started_at_utc": datetime.now(timezone.utc).isoformat()})
        try:
            if operation == "stop":
                result = deploy.send_shell(config, ids, STOP_COMMAND, seconds=120)
                verify_outputs(result, ids, "DROP_STOPPED")
                no_active_sessions(config, ids)
                aws("ec2", "stop-instances", InstanceIds=ids)
                wait_state(aws, config, ids, "stopped", ("running", "stopping", "stopped"))
            else:
                aws("ec2", "start-instances", InstanceIds=ids)
                wait_state(aws, config, ids, "running", ("stopped", "pending", "running"))
                deploy.wait_online(config, ids)
                outputs = deploy.send_shell(config, ids, health_command(record["sha256"], start=True), seconds=240)
                verify_outputs(outputs, ids, f"DROP_READY sha256={record['sha256']}")
            lab.write_json(config.directory / "last-operation.json",
                           {"operation": operation, "instance_ids": ids,
                            "completed_at_utc": datetime.now(timezone.utc).isoformat()})
        finally:
            lab.backup_state(state, config.directory)
        marker.unlink()
        if operation == "stop":
            print("LAB_STOPPED both EC2s stopped; EBS, S3 and DynamoDB storage remain")
        else:
            print("LAB_STARTED both applications verified; no data reset")


def status_locked(config, state, markers, probe=False):
    aws, ids, bucket, named = inventory(config, state)
    online = ssm_online(config, ids)
    for name, instance in sorted(named.items()):
        print(f"INSTANCE {name} {instance['InstanceId']} state={instance['State']['Name']} "
              f"ssm={'online' if instance['InstanceId'] in online else 'not-online'}")
    print("LAB_STATUS tables=verified bucket=verified")
    path = config.directory / "deployment.json"
    if not os.path.lexists(path):
        print("APPLICATION deployment record missing; recovery required")
        require(not probe, "Cannot probe an unverified deployment")
        return
    record = deployment_record(config, ids, bucket)
    print(f"ARTIFACT sha256={record['sha256']} strategy={record['strategy']}")
    if not probe:
        print("APPLICATION current HTTP health not checked; use status --probe")
        return
    require(not markers, "Resolve recovery markers before probing")
    require({v["State"]["Name"] for v in named.values()} == {"running"} and online == set(ids),
            "Both hosts must be running and SSM online")
    outputs = deploy.send_shell(config, ids, health_command(record["sha256"]), seconds=240)
    verify_outputs(outputs, ids, f"DROP_READY sha256={record['sha256']}")
    print("APPLICATION both HTTP health checks and artifact checks passed")


def check_port(port):
    require(port in (8080, 8081), "Only lab ports 8080 and 8081 are allowed")
    result = subprocess.run(["ss", "-H", "-ltn", f"sport = :{port}"],
                            capture_output=True, text=True, timeout=10, check=False)
    require(result.returncode == 0 and not result.stdout.strip(), "Selected local port is occupied")


def session_args(config, instance_id, port):
    require(re.fullmatch(r"i-(?:[0-9a-f]{8}|[0-9a-f]{17})", instance_id), "Invalid instance ID")
    require(port in (8080, 8081), "Invalid local port")
    return ["aws", "--profile", config.profile, "--region", prep.REGION,
            "--endpoint-url", f"https://ssm.{prep.REGION}.amazonaws.com",
            "--no-cli-pager", "--no-cli-auto-prompt", "ssm", "start-session",
            "--target", instance_id, "--document-name", "AWS-StartPortForwardingSession",
            "--parameters", json.dumps({"portNumber": ["8080"], "localPortNumber": [str(port)]})]


def foreground_session(args, seconds=3600):
    # Keep the shared lifecycle lock while the foreground session is alive.
    # Kill the whole process group if interrupted or past the session limit.
    proc = subprocess.Popen(args, env=prep.clean_environment(), start_new_session=True)
    try:
        require(proc.wait(timeout=seconds) == 0, "SSM session exited unsuccessfully")
    except BaseException:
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


def connect(config, args):
    lab.confirm(config, args.confirm)
    require(args.instance in ("app-01", "app-02"), "Invalid host selection")
    require(shutil.which("session-manager-plugin"), "Install Session Manager plugin first")
    port = 8080 if args.instance == "app-01" else 8081
    with prep.lifecycle_lock(config, shared=True) as state:
        lab.no_recovery_marker(config.directory)
        _, ids, bucket, named = inventory(config, state)
        deployment_record(config, ids, bucket)
        item = named[f"{config.name}-{args.instance}"]
        require(item["State"]["Name"] == "running", "Selected instance is not running")
        instance = item["InstanceId"]
        require(instance in ssm_online(config, ids), "Selected SSM agent is not online")
        check_port(port)
        print(f"CONNECT {args.instance} http://127.0.0.1:{port} (Ctrl-C to close; max 1 hour)", flush=True)
        foreground_session(session_args(config, instance, port))
