#!/usr/bin/env python3
"""Lab Manager: explicitly authorized, reviewed lifecycle operations."""
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
from datetime import datetime, timezone

import prepare_aws_experiment as prep

ROOT = Path(__file__).resolve().parent.parent
INFRA = ROOT / "infrastructure"
TF_FILES = {"versions.tf", "providers.tf", "variables.tf", "main.tf", "iam.tf", "outputs.tf"}
# The resource addresses below are the approved root configuration, not a
# permission to mutate arbitrary resources discovered by tags.
ADDRESSES = {
    "aws_vpc.lab", "aws_subnet.public", "aws_internet_gateway.lab",
    "aws_route_table.public", "aws_route_table_association.public",
    "aws_security_group.app", "aws_vpc_security_group_egress_rule.https",
    'aws_dynamodb_table.lab["products"]', 'aws_dynamodb_table.lab["orders"]',
    "aws_s3_bucket.assets", "aws_s3_bucket_public_access_block.assets",
    "aws_s3_bucket_ownership_controls.assets",
    "aws_s3_bucket_server_side_encryption_configuration.assets",
    "aws_s3_bucket_policy.tls", "aws_iam_role.app", "aws_iam_instance_profile.app",
    "aws_iam_role_policy_attachment.ssm", "aws_iam_role_policy.app", "aws_iam_policy.local_app",
    'aws_instance.app["app-01"]', 'aws_instance.app["app-02"]',
}
require = prep.require


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() if hasattr(hashlib, "file_digest") else hashlib.sha256(stream.read()).hexdigest()


def write_json(path, value):
    # Private directory and atomic replacement; no sensitive state printed.
    temp = path.with_name(path.name + ".tmp-" + secrets.token_hex(6))
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


def load_json(path):
    prep.private_path(path)
    value = json.loads(path.read_text(encoding="utf-8"))
    require(isinstance(value, dict), "Expected private JSON object")
    return value


def ensure_directory(path):
    path.mkdir(mode=0o700, exist_ok=True)
    prep.private_path(path, directory=True)


def initialize_directory(config):
    directory = config.directory
    for path in (directory.parents[2], directory.parents[1], directory.parent, directory):
        ensure_directory(path)
    return directory


def no_recovery_marker(directory):
    for name in ("matrix-in-progress", "lifecycle-in-progress"):
        require(not os.path.lexists(directory / name),
                f"Recovery required: {name}; do not perform another mutation")


def confirm(config, value):
    require(value == config.confirmation, "Exact account:region:lab confirmation required")


def check_identity(aws, config):
    identity = aws("sts", "get-caller-identity")
    require(identity.get("Account") == config.account, "AWS account mismatch")
    require(isinstance(identity.get("Arn"), str)
            and identity["Arn"].startswith(("arn:aws:iam::", "arn:aws:sts::"))
            and not identity["Arn"].endswith(":root"), "Use an authorized non-root identity")


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True, timeout=15).strip()


def configuration_fingerprint():
    require(not git("status", "--porcelain", "--untracked-files=normal"), "Use a clean checkout")
    actual = {p.name for p in INFRA.iterdir()
              if p.name.endswith((".tf", ".tf.json", ".auto.tfvars", ".auto.tfvars.json"))
              or p.name in ("terraform.tfvars", "terraform.tfvars.json")}
    require(actual == TF_FILES, "Unexpected Terraform configuration or automatic variable file")
    inputs = sorted(TF_FILES | {".terraform.lock.hcl"})
    for name in inputs:
        require((INFRA / name).is_file() and not (INFRA / name).is_symlink(),
                "Missing or linked Terraform configuration")
    return {"commit": git("rev-parse", "HEAD"), "files": {name: sha(INFRA / name) for name in inputs}}


def tf(*args, accepted=(0,), timeout=180):
    env = prep.clean_environment()
    env.pop("TF_CLI_CONFIG_FILE", None)
    # Keep the default working data directory so existing fixture/matrix
    # terraform show calls use the same installed provider schema.
    result = subprocess.run(["terraform", f"-chdir={INFRA}", *map(str, args)],
                            env=env, capture_output=True, text=True,
                            timeout=timeout, check=False)
    require(result.returncode in accepted,
            f"Terraform {args[0]} failed (exit {result.returncode}); do not retry blindly")
    return result.stdout


def tf_json(*args):
    result = json.loads(tf(*args))
    require(isinstance(result, dict), "Unexpected Terraform JSON")
    return result


def backup_state(state, directory):
    if not os.path.lexists(state):
        return None
    prep.private_path(state)
    backups = directory / "backups"
    ensure_directory(backups)
    target = backups / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + secrets.token_hex(6) + ".tfstate")
    with target.open("xb") as stream:
        os.chmod(target, 0o600)
        with state.open("rb") as original:
            shutil.copyfileobj(original, stream)
    require(sha(target) == sha(state), "State backup verification failed")
    return target


def validate_inputs(config, values):
    require(set(values) == {"expected_account_id", "region", "operator_profile", "lab_name",
                           "owner", "bucket_suffix", "ami_id", "availability_zone"},
            "Unexpected private input fields")
    for key, expected in {"expected_account_id": config.account, "region": prep.REGION,
                          "operator_profile": config.profile, "lab_name": config.name,
                          "owner": config.owner}.items():
        require(values[key] == expected, f"Private inputs mismatch: {key}")
    require(re.fullmatch(r"[0-9a-f]{16}", values["bucket_suffix"]), "Invalid bucket suffix")
    require(re.fullmatch(r"ami-(?:[0-9a-f]{8}|[0-9a-f]{17})", values["ami_id"]), "Invalid AMI ID")
    require(re.fullmatch(r"us-east-1[a-z]", values["availability_zone"]), "Invalid AZ")
    return values


def check_ami_and_zone(aws, values):
    images = aws("ec2", "describe-images", ImageIds=[values["ami_id"]], Owners=["amazon"])["Images"]
    require(len(images) == 1, "AMI not found under Amazon ownership")
    image = images[0]
    require(image.get("ImageId") == values["ami_id"] and image.get("Architecture") == "arm64"
            and image.get("State") == "available" and image.get("RootDeviceType") == "ebs"
            and re.fullmatch(r"al2023-ami-2023\..*-arm64", image.get("Name", "")),
            "AMI must be available standard AL2023 ARM64")
    root = [mapping["Ebs"] for mapping in image.get("BlockDeviceMappings", [])
            if mapping.get("DeviceName") == image.get("RootDeviceName") and "Ebs" in mapping]
    require(len(root) == 1 and 0 < root[0].get("VolumeSize", 0) <= 8, "AMI root disk exceeds approved 8 GiB")
    offerings = aws("ec2", "describe-instance-type-offerings", LocationType="availability-zone",
                    Filters=[{"Name": "instance-type", "Values": ["t4g.small"]},
                             {"Name": "location", "Values": [values["availability_zone"]]}])
    require(any(o.get("InstanceType") == "t4g.small" and o.get("Location") == values["availability_zone"]
                for o in offerings["InstanceTypeOfferings"]), "Instance type not offered in selected AZ")


def check_initial_collisions(aws, config):
    # Explicit named resources and VPC/EC2 name/tag matches. Absence is not
    # proof against arbitrary renamed/untagged resources or another operator.
    table_names = aws("dynamodb", "list-tables").get("TableNames")
    require(isinstance(table_names, list) and not any(config.table(kind) in table_names
                for kind in ("products", "orders")), "Existing lab table; investigate or import")
    filters = [{"Name": "tag:Name", "Values": [f"{config.name}-app-01", f"{config.name}-app-02"]},
               {"Name": "instance-state-name", "Values": ["pending", "running", "stopping", "stopped", "shutting-down"]}]
    require(not aws("ec2", "describe-instances", Filters=filters)["Reservations"], "Existing lab instances")
    require(not aws("ec2", "describe-vpcs", Filters=[{"Name": "tag:Name",
                "Values": [f"{config.name}-vpc"]}])["Vpcs"], "Existing lab VPC")
    # Additional read-only listing via the same explicit regional endpoint.
    def listing(service, operation, endpoint, extra=()):
        return prep.command_json(["aws", "--profile", config.profile, "--region", prep.REGION,
            "--endpoint-url", endpoint, "--no-cli-pager", "--no-cli-auto-prompt",
            "--cli-connect-timeout", "5", "--cli-read-timeout", "15", "--output", "json",
            service, operation, *extra])
    buckets = listing("s3api", "list-buckets", "https://s3.us-east-1.amazonaws.com")["Buckets"]
    require(not any(b["Name"].startswith(config.name + "-assets-") for b in buckets), "Existing lab bucket")
    roles = listing("iam", "list-roles", "https://iam.amazonaws.com")["Roles"]
    require(not any(r["RoleName"] == config.name + "-ec2" for r in roles), "Existing lab role")
    profiles = listing("iam", "list-instance-profiles", "https://iam.amazonaws.com")["InstanceProfiles"]
    require(not any(p["InstanceProfileName"] == config.name + "-ec2" for p in profiles),
            "Existing lab instance profile")
    policies = listing("iam", "list-policies", "https://iam.amazonaws.com", ("--scope", "Local"))["Policies"]
    require(not any(p["PolicyName"] == config.name + "-local-app" for p in policies), "Existing lab policy")


def initial_inputs(config, args, aws, state):
    directory = config.directory
    path = directory / "inputs.json"
    if os.path.lexists(path):
        values = validate_inputs(config, load_json(path))
        require(not args.ami or args.ami == values["ami_id"], "AMI differs from persisted input")
        require(not args.az or args.az == values["availability_zone"], "AZ differs from persisted input")
        if not state.exists():
            require(args.new_lab and not os.path.lexists(directory / "applied-once")
                    and not os.path.lexists(directory / "backups"),
                    "State missing; recover the original state, do not recreate")
            check_initial_collisions(aws, config)
        check_ami_and_zone(aws, values)
        return values
    require(args.new_lab and not os.path.lexists(state) and not os.path.lexists(directory / "applied-once")
            and not os.path.lexists(directory / "backups"), "Missing inputs/state; explicit new-lab required")
    values = validate_inputs(config, {
        "expected_account_id": config.account, "region": prep.REGION,
        "operator_profile": config.profile, "lab_name": config.name, "owner": config.owner,
        "bucket_suffix": secrets.token_hex(8), "ami_id": args.ami or "",
        "availability_zone": args.az or "",
    })
    check_initial_collisions(aws, config)
    check_ami_and_zone(aws, values)
    write_json(path, values)
    return values


def state_inventory(config, state):
    data = tf_json("show", "-json", state)
    ids = prep.validate_inventory(config, data)
    root = data["values"]["root_module"]
    require({r["address"] for r in root["resources"] if r["mode"] == "managed"} == ADDRESSES,
            "Unexpected or incomplete managed resource inventory")
    return data, ids


def inspect_plan(data, initial):
    require(str(data.get("format_version", "")).split(".")[0] == "1", "Unknown plan format")
    require(data.get("errored") is False and data.get("complete") is True, "Incomplete or errored plan")
    changes = data.get("resource_changes")
    require(isinstance(changes, list), "Missing resource changes")
    counts = {"create": 0, "update": 0, "no-op": 0}
    seen = set()
    for item in changes:
        if item.get("mode") == "data":
            require(item.get("address") == "data.aws_ami.al2023", "Unexpected data source")
            continue
        address = item.get("address")
        require(item.get("mode") == "managed" and address in ADDRESSES and address not in seen,
                "Unexpected or duplicate planned resource")
        seen.add(address)
        actions = item["change"]["actions"]
        require(actions in (["create"], ["update"], ["no-op"]),
                "Plan contains a deletion, replacement or unsupported action")
        counts[actions[0]] += 1
    require(seen == ADDRESSES, "Plan does not cover the complete lab")
    if initial:
        require(counts["create"] == len(ADDRESSES), "New lab must create exactly the approved resources")
    else:
        require(counts["create"] == 0, "Existing lab plan cannot silently recreate missing resources")
    return counts


def plan(config, args):
    confirm(config, args.confirm)
    fingerprint = configuration_fingerprint()
    directory = initialize_directory(config)
    with prep.lifecycle_lock(config, allow_missing=True) as state:
        no_recovery_marker(directory)
        aws = prep.Aws(config)
        check_identity(aws, config)
        if os.path.lexists(state):
            require(not args.new_lab, "Existing state: do not use --new-lab")
            state_inventory(config, state)
            prep.verify_identity(aws, config)
            backup_state(state, directory)
        values = initial_inputs(config, args, aws, state)
        inputs = directory / "inputs.json"
        # Refuse a local state accidentally left by a direct Terraform command.
        require(not any(os.path.lexists(INFRA / name) for name in
                        ("terraform.tfstate", "terraform.tfstate.backup", "terraform.tfstate.d")),
                "Unexpected repository-local state; investigate before continuing")
        tf("fmt", "-recursive", "-check")
        tf("init", "-reconfigure", "-input=false", "-lockfile=readonly", "-lock-timeout=30s",
           f"-backend-config=path={state}", timeout=240)
        tf("validate")
        plans = directory / "plans"
        ensure_directory(plans)
        target = plans / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + secrets.token_hex(6))
        ensure_directory(target)
        plan_file = target / "review.tfplan"
        require(configuration_fingerprint() == fingerprint, "Configuration changed during initialization")
        initial = not state.exists()
        previous_state_hash = sha(state) if state.exists() else None
        tf("plan", "-input=false", "-lock-timeout=30s", "-detailed-exitcode", "-no-color",
           f"-var-file={inputs}", f"-out={plan_file}", accepted=(0, 2), timeout=300)
        prep.private_path(plan_file)
        counts = inspect_plan(tf_json("show", "-json", plan_file), initial)
        require(configuration_fingerprint() == fingerprint, "Configuration changed during planning")
        require((sha(state) if state.exists() else None) == previous_state_hash,
                "State changed during planning; reconcile before proceeding")
        review = tf("show", "-no-color", plan_file)
        # Review privately in the terminal; never include this in public evidence.
        write_json(target / "manifest.json", {
            "identity": config.confirmation, "fingerprint": fingerprint, "input_sha256": sha(inputs),
            "state_sha256": previous_state_hash, "plan_sha256": sha(plan_file),
            "counts": counts, "created_at_utc": datetime.now(timezone.utc).isoformat(),
        })
        print(review)
        print(f"PLAN_SAVED {target.name} create={counts['create']} update={counts['update']} no_op={counts['no-op']}")
        print(f"PLAN_SHA256 {sha(plan_file)}")
        print("No apply performed. Review locally; do not publish the saved plan.")


def status(config, probe=False):
    import aws_lab_operations as operations
    directory = config.directory
    if not os.path.lexists(directory):
        require(not probe, "No private state directory to probe")
        print("LAB_STATUS no_private_state_directory (cloud absence not verified)")
        return
    with prep.lifecycle_lock(config, allow_missing=True, shared=not probe) as state:
        markers = [name for name in ("matrix-in-progress", "lifecycle-in-progress")
                   if os.path.lexists(directory / name)]
        if markers:
            print("RECOVERY_REQUIRED " + ",".join(markers))
        if not state.exists():
            require(not probe, "No state to probe")
            print("LAB_STATUS missing_state; no cloud absence claim")
            return
        operations.status_locked(config, state, markers, probe)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    subs.add_parser("doctor", help="Local tool versions only; no AWS credentials or API calls")
    planning = subs.add_parser("plan", help="Save and review a plan; never apply")
    planning.add_argument("--confirm", required=True)
    planning.add_argument("--new-lab", action="store_true")
    planning.add_argument("--ami")
    planning.add_argument("--az")
    status_parser = subs.add_parser("status", help="Verified resources and optional HTTP readiness probe")
    status_parser.add_argument("--probe", action="store_true", help="Explicit SSM read-only HTTP/artefact check")
    for name in ("start", "stop"):
        operation = subs.add_parser(name)
        operation.add_argument("--confirm", required=True)
        operation.add_argument("--writers-stopped", action="store_true")
    connection = subs.add_parser("connect")
    connection.add_argument("--confirm", required=True)
    connection.add_argument("--instance", required=True, choices=("app-01", "app-02"))
    deployment = subs.add_parser("deploy", help="Reviewed first deployment (explicit live authorization required)")
    deployment.add_argument("--confirm", required=True)
    deployment.add_argument("--plan-id", required=True)
    deployment.add_argument("--approve-sha256", required=True)
    recovery_bootstrap = subs.add_parser("recover-bootstrap", help="Resume bootstrap after a reconciled first apply")
    recovery_bootstrap.add_argument("--confirm", required=True)
    recovery_bootstrap.add_argument("--approve-state-sha256", required=True)
    import aws_lab_cleanup as cleanup
    cleanup.add_commands(subs)
    args = parser.parse_args()
    try:
        if args.command == "doctor":
            import aws_lab_preflight as preflight
            return preflight.doctor()
        config = prep.Config.from_env(os.environ)
        prep.require_live_confirmation(config, os.environ)
        if args.command == "plan":
            plan(config, args)
        elif args.command == "status":
            status(config, args.probe)
        elif args.command in ("start", "stop", "connect"):
            import aws_lab_operations as operations
            if args.command == "connect":
                operations.connect(config, args)
            else:
                operations.change_state(config, args, args.command)
        elif args.command == "destroy-plan":
            cleanup.destroy_plan(config, args)
        elif args.command == "destroy":
            cleanup.destroy(config, args)
        elif args.command == "recover":
            cleanup.recover(config, args)
        elif args.command == "deploy":
            import aws_lab_deploy as deployment
            deployment.deploy(config, args)
        elif args.command == "recover-bootstrap":
            import aws_lab_deploy as deployment
            deployment.recover_bootstrap(config, args)
    except KeyboardInterrupt:
        print("Interrupted; check recovery markers and actual resource state", file=sys.stderr)
        return 130
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"LAB_MANAGER_REFUSED: {exc if isinstance(exc, prep.Refusal) else type(exc).__name__}",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
