"""Reviewed first deployment and SSM bootstrap. CLI activation awaits cleanup."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile
import time
from datetime import datetime, timezone

import aws_lab as lab
import prepare_aws_experiment as prep

require = prep.require
IMAGES = ("headphones.webp", "smartwatch.webp", "keyboard.webp", "mouse.webp")
BOOTSTRAP = lab.INFRA / "bootstrap-app.sh"
SSM_DOCUMENT = "AWS-RunShellScript"


def verified_plan(config, state, plan_id, approved_sha):
    require(re.fullmatch(r"\d{8}T\d{6}Z-[0-9a-f]{12}", plan_id or ""), "Invalid plan ID")
    require(re.fullmatch(r"[0-9a-f]{64}", approved_sha or ""), "Explicit reviewed SHA-256 required")
    directory = config.directory
    plans = directory / "plans"
    target = plans / plan_id
    prep.private_path(plans, directory=True)
    prep.private_path(target, directory=True)
    manifest = lab.load_json(target / "manifest.json")
    file = target / "review.tfplan"
    prep.private_path(file)
    inputs = directory / "inputs.json"
    values = lab.validate_inputs(config, lab.load_json(inputs))
    require(manifest["identity"] == config.confirmation, "Plan identity mismatch")
    require(manifest["fingerprint"] == lab.configuration_fingerprint(), "Checkout/configuration changed; replan")
    require(manifest["input_sha256"] == lab.sha(inputs), "Inputs changed; replan")
    require(manifest["state_sha256"] == (lab.sha(state) if state.exists() else None),
            "State changed; replan")
    require(manifest["plan_sha256"] == approved_sha == lab.sha(file), "Reviewed plan hash mismatch")
    # First deployment only. Existing deployment must not be reseeded or silently
    # replaced. Updates/recovery are deliberately separate operations.
    require(not os.path.lexists(state) and not os.path.lexists(directory / "applied-once"),
            "First deployment only; existing or previously attempted lab requires lifecycle recovery")
    data = lab.tf_json("show", "-json", file)
    counts = lab.inspect_plan(data, True)
    require(manifest["counts"] == counts, "Saved plan actions differ from manifest")
    plan_vars = data["variables"]
    require({key: item["value"] for key, item in plan_vars.items()} == values,
            "Saved plan variable values differ from private inputs")
    return file, values, manifest["fingerprint"]["commit"]


def cloud(config, service, operation, **parameters):
    endpoint = {"s3api": f"https://s3.{prep.REGION}.amazonaws.com",
                "ssm": f"https://ssm.{prep.REGION}.amazonaws.com"}[service]
    args = ["aws", "--profile", config.profile, "--region", prep.REGION,
            "--endpoint-url", endpoint, "--no-cli-pager", "--no-cli-auto-prompt",
            "--cli-connect-timeout", "5", "--cli-read-timeout", "30",
            "--output", "json", service, operation]
    if parameters:
        args += ["--cli-input-json", json.dumps(parameters, separators=(",", ":"))]
    if operation == "get-bucket-versioning":
        # An unversioned bucket can produce an empty successful CLI response.
        result = subprocess.run(args, env=prep.clean_environment(), capture_output=True,
                                text=True, timeout=90, check=False)
        require(result.returncode == 0, "Bucket versioning query failed")
        value = json.loads(result.stdout) if result.stdout.strip() else {}
        require(isinstance(value, dict), "Invalid bucket versioning response")
        return value
    return prep.command_json(args, timeout=90)


def instances(aws, config, ids, required_state=None):
    response = aws("ec2", "describe-instances", InstanceIds=ids)
    require(all(r.get("OwnerId") == config.account for r in response["Reservations"]), "EC2 owner mismatch")
    found = [i for r in response["Reservations"] for i in r["Instances"]]
    require(sorted(i["InstanceId"] for i in found) == sorted(ids) and len(set(ids)) == 2,
            "EC2 inventory mismatch")
    named = {}
    for item in found:
        name = next((tag["Value"] for tag in item.get("Tags", []) if tag["Key"] == "Name"), "")
        prep.verify_tags(item.get("Tags"), config.tags(name))
        require(name not in named, "Duplicate instance name")
        if required_state:
            require(item["State"]["Name"] == required_state, "Unexpected instance state")
        named[name] = item
    require(set(named) == {config.name + "-app-01", config.name + "-app-02"}, "EC2 names mismatch")
    return named


def bucket_verify(config, bucket):
    def request(operation):
        return cloud(config, "s3api", operation, Bucket=bucket, ExpectedBucketOwner=config.account)
    prep.verify_tags(request("get-bucket-tagging")["TagSet"], config.tags(bucket))
    require(request("get-bucket-location").get("LocationConstraint") in ("us-east-1", None, ""),
            "Unexpected bucket region")
    block = request("get-public-access-block")["PublicAccessBlockConfiguration"]
    require(all(block.get(key) is True for key in ("BlockPublicAcls", "IgnorePublicAcls",
                "BlockPublicPolicy", "RestrictPublicBuckets")), "Bucket public access protections missing")
    controls = request("get-bucket-ownership-controls")["OwnershipControls"]["Rules"]
    require(controls == [{"ObjectOwnership": "BucketOwnerEnforced"}], "Unexpected S3 ownership controls")
    rules = request("get-bucket-encryption")["ServerSideEncryptionConfiguration"]["Rules"]
    require(len(rules) == 1 and rules[0]["ApplyServerSideEncryptionByDefault"]["SSEAlgorithm"] == "AES256",
            "Unexpected bucket encryption")
    version = request("get-bucket-versioning")
    require(not version.get("Status") and not version.get("MFADelete"), "Unexpected bucket versioning")
    policy = json.loads(request("get-bucket-policy")["Policy"])
    require(any(s.get("Effect") == "Deny" and s.get("Principal") == "*" and s.get("Action") == "s3:*"
                and sorted(s.get("Resource", [])) == sorted([f"arn:aws:s3:::{bucket}", f"arn:aws:s3:::{bucket}/*"])
                and s.get("Condition") == {"Bool": {"aws:SecureTransport": "false"}}
                for s in policy["Statement"]), "TLS-only bucket policy missing")


def managed_bucket(config, data, values):
    bucket = data["values"]["outputs"]["assets_bucket_name"]["value"]
    require(bucket == f"{config.name}-assets-{values['bucket_suffix']}", "Bucket output mismatch")
    resources = data["values"]["root_module"]["resources"]
    require(sum(r["address"] == "aws_s3_bucket.assets" and r["values"].get("bucket") == bucket
                for r in resources) == 1, "Bucket inventory mismatch")
    return bucket


def wait_online(config, ids, seconds=300):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        result = cloud(config, "ssm", "describe-instance-information",
                       Filters=[{"Key": "InstanceIds", "Values": ids}])
        rows = result["InstanceInformationList"]
        require(all(row["InstanceId"] in ids for row in rows), "Unexpected SSM instance")
        if sorted(row["InstanceId"] for row in rows if row["PingStatus"] == "Online") == sorted(ids):
            return
        time.sleep(5)
    raise prep.Refusal("SSM readiness timeout")


def send_shell(config, ids, command, seconds=600):
    response = cloud(config, "ssm", "send-command", InstanceIds=ids, DocumentName=SSM_DOCUMENT,
                     Parameters={"commands": [command], "executionTimeout": [str(seconds)]},
                     TimeoutSeconds=60, MaxConcurrency="2", MaxErrors="0",
                     Comment="DROP lab approved operation")
    command_id = response["Command"]["CommandId"]
    require(re.fullmatch(r"[0-9a-f-]{36}", command_id), "Unexpected SSM command ID")
    # Record the command immediately; an interruption must leave a recovery ID.
    lab.write_json(config.directory / "last-ssm-command.json", {"command_id": command_id, "instance_ids": ids})
    print(f"SSM_COMMAND {command_id}", flush=True)
    deadline = time.monotonic() + seconds + 90
    while time.monotonic() < deadline:
        result = cloud(config, "ssm", "list-command-invocations", CommandId=command_id, Details=True)
        rows = result["CommandInvocations"]
        require(all(row.get("CommandId") == command_id and row["InstanceId"] in ids for row in rows),
                "Unexpected SSM command invocation")
        require(len({row["InstanceId"] for row in rows}) == len(rows), "Duplicate invocation")
        require(all(row["Status"] in ("Pending", "InProgress", "Delayed", "Success") for row in rows),
                "SSM command failed; reconcile actual host state")
        if sorted(row["InstanceId"] for row in rows if row["Status"] == "Success") == sorted(ids):
            outputs = {}
            for row in rows:
                plugins = row["CommandPlugins"]
                require(len(plugins) == 1 and plugins[0]["Status"] == "Success"
                        and plugins[0]["ResponseCode"] == 0, "SSM plugin not successful")
                outputs[row["InstanceId"]] = plugins[0].get("Output", "")
            return outputs
        time.sleep(5)
    raise prep.Refusal("SSM command timeout; remote outcome may be unknown")


def build(config, commit, directory):
    # Archive only the reviewed lab subtree into a private build directory.
    # A clean build never deletes historical target/experiment-evidence.
    require(re.fullmatch(r"[0-9a-f]{40}", commit), "Invalid reviewed commit")
    java = subprocess.check_output(["java", "-version"], stderr=subprocess.STDOUT, text=True, timeout=15)
    require(re.search(r'version "25([.+-]|")', java), "Java 25 required")
    builds = directory / "builds"
    lab.ensure_directory(builds)
    build_dir = Path(tempfile.mkdtemp(prefix="deploy-", dir=builds))
    # git archive pathspecs are relative to the working directory.
    archive = subprocess.check_output(["git", "archive", commit, "--", "labs/black-friday-concurrency"],
                                      cwd=lab.ROOT.parents[1], timeout=60)
    subprocess.run(["tar", "-xf", "-", "-C", str(build_dir)], input=archive, check=True, timeout=60)
    source = build_dir / "labs" / "black-friday-concurrency"
    env = prep.clean_environment()
    env = {key: value for key, value in env.items() if not key.startswith(("LAB_", "SPRING_", "MAVEN_"))
           and key not in ("JAVA_TOOL_OPTIONS", "_JAVA_OPTIONS", "JDK_JAVA_OPTIONS")}
    with (build_dir / "build.log").open("x", encoding="utf-8") as log:
        subprocess.run(["./mvnw", "-DskipTests", "clean", "package"], cwd=source, env=env,
                       stdout=log, stderr=subprocess.STDOUT, check=True, timeout=300)
    jar = source / "target" / "black-friday-concurrency-0.0.1-SNAPSHOT.jar"
    require(jar.is_file() and jar.stat().st_size > 0, "Executable JAR missing")
    return jar, source / "src/main/resources/static/images"


def upload(config, bucket, key, file, content_type):
    require(file.is_file() and not file.is_symlink(), "Missing or linked artifact")
    digest = hashlib.sha256(file.read_bytes()).digest()
    checksum = base64.b64encode(digest).decode("ascii")
    # CLI blob inputs are fileb:// for blob parameters, but PutObject Body is a
    # streaming file argument; use explicit --body rather than JSON.
    args = ["aws", "--profile", config.profile, "--region", prep.REGION,
            "--endpoint-url", f"https://s3.{prep.REGION}.amazonaws.com",
            "--no-cli-pager", "--no-cli-auto-prompt", "--cli-connect-timeout", "5",
            "--cli-read-timeout", "60", "--output", "json", "s3api", "put-object",
            "--bucket", bucket, "--expected-bucket-owner", config.account, "--key", key,
            "--body", str(file), "--content-type", content_type, "--server-side-encryption", "AES256",
            "--checksum-sha256", checksum, "--if-none-match", "*"]
    result = prep.command_json(args, timeout=120)
    require(result.get("ChecksumSHA256") == checksum, "S3 checksum mismatch")
    return digest.hex()


def bootstrap_command(config, bucket, key, checksum):
    require(re.fullmatch(r"[0-9a-f]{64}", checksum), "Invalid artifact checksum")
    script = BOOTSTRAP.read_text(encoding="utf-8")
    values = [config.account, prep.REGION, config.name, bucket, key, checksum]
    return "bash -c " + shlex.quote(script) + " -- " + " ".join(shlex.quote(v) for v in values)


def complete_bootstrap(config, aws, state, values, commit, jar, image_dir):
    directory = config.directory
    data, ids = lab.state_inventory(config, state)
    prep.verify_identity(aws, config)
    instances(aws, config, ids, "running")
    bucket = managed_bucket(config, data, values)
    bucket_verify(config, bucket)
    wait_online(config, ids)
    checksum = lab.sha(jar)
    key = f"artifacts/{commit}/{checksum}.jar"
    require(upload(config, bucket, key, jar, "application/java-archive") == checksum,
            "Artifact checksum changed")
    for name in IMAGES:
        upload(config, bucket, "images/" + name, image_dir / name, "image/webp")
    # New instances have no application installed; seed missing only.
    prep.seed(aws, config)
    results = send_shell(config, ids, bootstrap_command(config, bucket, key, checksum))
    require(set(results) == set(ids) and all(f"DROP_READY sha256={checksum}" in out.splitlines()
            for out in results.values()), "Missing remote readiness/checksum marker")
    lab.write_json(directory / "deployment.json", {
        "commit": commit, "artifact_key": key, "sha256": checksum,
        "instance_ids": ids, "bucket": bucket, "strategy": "transactional",
        "completed_at_utc": datetime.now(timezone.utc).isoformat()})


def deploy(config, args):
    lab.confirm(config, args.confirm)
    directory = config.directory
    with prep.lifecycle_lock(config, allow_missing=True) as state:
        lab.no_recovery_marker(directory)
        aws = prep.Aws(config)
        lab.check_identity(aws, config)
        file, values, commit = verified_plan(config, state, args.plan_id, args.approve_sha256)
        lab.check_initial_collisions(aws, config)
        lab.check_ami_and_zone(aws, values)
        prep.verify_local_ports()
        jar, image_dir = build(config, commit, directory)
        # Reinitialize the exact backend and recheck reviewed artifacts before apply.
        lab.tf("init", "-reconfigure", "-input=false", "-lockfile=readonly", "-lock-timeout=30s",
               f"-backend-config=path={state}", timeout=240)
        checked, _, _ = verified_plan(config, state, args.plan_id, args.approve_sha256)
        require(checked == file, "Plan changed")
        lab.check_identity(aws, config)
        lab.check_initial_collisions(aws, config)
        marker = directory / "lifecycle-in-progress"
        lab.write_json(marker, {"operation": "deploy", "plan_id": args.plan_id,
                               "started_at_utc": datetime.now(timezone.utc).isoformat()})
        lab.write_json(directory / "applied-once", {"plan_id": args.plan_id})
        lab.backup_state(state, directory)
        try:
            lab.tf("apply", "-input=false", "-lock-timeout=30s", "-no-color", file, timeout=900)
            complete_bootstrap(config, aws, state, values, commit, jar, image_dir)
        finally:
            # No rollback or marker removal on failure. Even an interrupted apply
            # may have created billable resources.
            lab.backup_state(state, directory)
        marker.unlink()
        print("LAB_DEPLOYED two application hosts verified; resources remain billable")


def recover_bootstrap(config, args):
    """One-time recovery after a failed first apply was reconciled externally."""
    import aws_lab_cleanup as cleanup

    lab.confirm(config, args.confirm)
    directory = config.directory
    with prep.lifecycle_lock(config) as state:
        require(re.fullmatch(r"[0-9a-f]{64}", args.approve_state_sha256 or "")
                and lab.sha(state) == args.approve_state_sha256, "Reviewed state hash mismatch")
        marker = directory / "lifecycle-in-progress"
        original = lab.load_json(marker)
        applied = lab.load_json(directory / "applied-once")
        require(original.get("operation") == "deploy" and
                original.get("plan_id") == applied.get("plan_id"), "Not a recoverable first apply")
        require(not any(os.path.lexists(directory / name) for name in
                        ("matrix-in-progress", "deployment.json", "last-ssm-command.json")),
                "Previous bootstrap or matrix activity; reconcile before continuing")
        fingerprint = lab.configuration_fingerprint()
        values = cleanup.private_inputs(config)
        aws = prep.Aws(config)
        lab.check_identity(aws, config)
        data, ids = lab.state_inventory(config, state)
        records = cleanup.identity_from_state(config, cleanup.state_resources(data), values)
        require(not cleanup.verify_live(config, aws, records, require_stopped=False),
                "Bucket must be empty before first bootstrap recovery")
        prep.verify_identity(aws, config)
        instances(aws, config, ids, "running")
        bucket_verify(config, managed_bucket(config, data, values))
        for kind in ("products", "orders"):
            page = aws("dynamodb", "scan", TableName=config.table(kind),
                       ConsistentRead=True, Select="COUNT", Limit=1)
            require(page["Count"] == 0 and not page.get("LastEvaluatedKey"),
                    "Unexpected existing application data; reconcile")
        prep.verify_local_ports()
        wait_online(config, ids)
        commit = fingerprint["commit"]
        jar, image_dir = build(config, commit, directory)
        require(lab.configuration_fingerprint() == fingerprint and
                lab.sha(state) == args.approve_state_sha256, "Checkout or state changed")
        lab.backup_state(state, directory)
        # Preserve original marker inside replacement. No automatic retry after
        # any bootstrap side effect, even if SSM was never reached.
        lab.write_json(marker, {"operation": "bootstrap-recovery", "previous": original,
                               "commit": commit, "state_sha256": args.approve_state_sha256})
        try:
            complete_bootstrap(config, aws, state, values, commit, jar, image_dir)
        finally:
            lab.backup_state(state, directory)
        marker.unlink()
        print("LAB_DEPLOYED two application hosts verified; resources remain billable")
