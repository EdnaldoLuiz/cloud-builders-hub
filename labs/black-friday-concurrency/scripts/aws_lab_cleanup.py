"""Reviewed teardown and explicit recovery of a disposable lab."""
import argparse
import base64
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import secrets
import sys
import time

import aws_lab as lab
import aws_lab_deploy as deploy
import aws_lab_operations as ops
import prepare_aws_experiment as prep

require = prep.require
PLAN_ID = r"\d{8}T\d{6}Z-[0-9a-f]{12}"
HASH = r"[0-9a-f]{64}"
MARKERS = ("matrix-in-progress", "lifecycle-in-progress")
EC2_RESOURCES = {
    "aws_vpc.lab": ("describe-vpcs", "vpc-id", "Vpcs", "VpcId", "-vpc"),
    "aws_subnet.public": ("describe-subnets", "subnet-id", "Subnets", "SubnetId", "-subnet"),
    "aws_internet_gateway.lab": ("describe-internet-gateways", "internet-gateway-id", "InternetGateways", "InternetGatewayId", "-igw"),
    "aws_route_table.public": ("describe-route-tables", "route-table-id", "RouteTables", "RouteTableId", "-routes"),
    "aws_security_group.app": ("describe-security-groups", "group-id", "SecurityGroups", "GroupId", "-app-sg"),
    "aws_vpc_security_group_egress_rule.https": ("describe-security-group-rules", "security-group-rule-id", "SecurityGroupRules", "SecurityGroupRuleId", "-https-egress"),
}


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def ec2_find(aws, operation, key, ids, collection):
    if not ids:
        return []
    response = aws("ec2", operation, Filters=[{"Name": key, "Values": ids}])
    require(not response.get("NextToken"), "Unexpected EC2 pagination")
    return response[collection]


def state_resources(data):
    require(str(data.get("format_version", "")).split(".")[0] == "1", "Unsupported state format")
    root = data.get("values", {}).get("root_module", {})
    require(not root.get("child_modules"), "Unexpected child modules")
    resources = {}
    for row in root.get("resources", []):
        address = row["address"]
        if row["mode"] == "data":
            require(address == "data.aws_ami.al2023", "Unexpected data source")
            continue
        require(row["mode"] == "managed" and address in lab.ADDRESSES and address not in resources,
                "Unexpected or duplicate managed resource")
        value = row["values"]
        require(isinstance(value.get("id"), str) and bool(value["id"]), "Missing managed resource ID")
        resources[address] = value
    return resources


def private_inputs(config):
    return lab.validate_inputs(config, lab.load_json(config.directory / "inputs.json"))


def identity_from_state(config, resources, values):
    """Record exact IDs and reject foreign names/ARNs even in incomplete state."""
    bucket = f"{config.name}-assets-{values['bucket_suffix']}"
    records = {"instances": {}, "volumes": {}, "network": {}, "tables": [],
               "bucket": None, "role": None, "profile": None, "policy": None}
    for addr, resource in resources.items():
        ident = resource["id"]
        if addr.startswith("aws_instance.app["):
            name = config.name + "-" + addr.split('"')[1]
            require(re.fullmatch(r"i-(?:[0-9a-f]{8}|[0-9a-f]{17})", ident)
                    and resource.get("tags", {}).get("Name") == name, "Foreign instance in state")
            blocks = resource.get("root_block_device", [])
            require(len(blocks) == 1 and blocks[0].get("delete_on_termination") is True,
                    "Root volume deletion not verified")
            volume = blocks[0]["volume_id"]
            require(re.fullmatch(r"vol-(?:[0-9a-f]{8}|[0-9a-f]{17})", volume), "Invalid root volume")
            require(ident not in records["instances"] and volume not in records["volumes"],
                    "Duplicate instance or volume ID")
            records["instances"][ident] = name
            records["volumes"][volume] = name + "-root"
        elif addr in EC2_RESOURCES:
            require(resource.get("tags", {}).get("Name") == config.name + EC2_RESOURCES[addr][4],
                    "Foreign network resource in state")
            records["network"][addr] = ident
        elif addr.startswith("aws_dynamodb_table.lab["):
            kind = addr.split('"')[1]
            require(ident == config.table(kind) and resource.get("arn") == config.arn(kind),
                    "Foreign DynamoDB table in state")
            records["tables"].append(kind)
        elif addr == "aws_s3_bucket.assets":
            require(ident == resource.get("bucket") == bucket, "Foreign bucket in state")
            records["bucket"] = bucket
        elif addr.startswith("aws_s3_bucket_"):
            require(resource.get("bucket") == bucket, "Foreign bucket control in state")
        elif addr == "aws_iam_role.app":
            name = config.name + "-ec2"
            require(ident == name and resource.get("arn") == f"arn:aws:iam::{config.account}:role/{name}",
                    "Foreign role in state")
            records["role"] = name
        elif addr == "aws_iam_instance_profile.app":
            name = config.name + "-ec2"
            require(ident == name and resource.get("arn") == f"arn:aws:iam::{config.account}:instance-profile/{name}",
                    "Foreign profile in state")
            records["profile"] = name
        elif addr == "aws_iam_policy.local_app":
            arn = f"arn:aws:iam::{config.account}:policy/{config.name}-local-app"
            require(ident == arn and resource.get("arn") == arn, "Foreign policy in state")
            records["policy"] = arn
        elif addr in ("aws_iam_role_policy.app", "aws_iam_role_policy_attachment.ssm"):
            require(resource.get("role") == config.name + "-ec2", "Foreign role binding")
            if addr.endswith(".ssm"):
                require(resource.get("policy_arn") == "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore",
                        "Unexpected managed role attachment")
            else:
                require(resource.get("name") == config.name + "-runtime", "Unexpected inline policy")
        elif addr == "aws_route_table_association.public":
            require(resource.get("subnet_id") == resources.get("aws_subnet.public", {}).get("id")
                    and resource.get("route_table_id") == resources.get("aws_route_table.public", {}).get("id")
                    and resource.get("subnet_id") and resource.get("route_table_id"),
                    "Unexpected route association")
    require(len(records["instances"]) == len(records["volumes"]), "Duplicate instance/volume identity")
    require(records["bucket"] or not any(a.startswith("aws_s3_bucket_") for a in resources),
            "Bucket controls without bucket state; manual reconciliation required")
    require(records["role"] or not any(a in resources for a in
            ("aws_iam_role_policy.app", "aws_iam_role_policy_attachment.ssm")),
            "Role bindings without role state; manual reconciliation required")
    records["tables"].sort()
    return records


def iam(config, operation, **parameters):
    args = ["aws", "--profile", config.profile, "--region", prep.REGION, "--endpoint-url",
            "https://iam.amazonaws.com", "--no-cli-pager", "--no-cli-auto-prompt",
            "--cli-connect-timeout", "5", "--cli-read-timeout", "15", "--output", "json",
            "iam", operation]
    if parameters:
        args += ["--cli-input-json", json.dumps(parameters, separators=(",", ":"))]
    return prep.command_json(args)


def live_instances(aws, config, records):
    ids = list(records["instances"])
    rows = ec2_find(aws, "describe-instances", "instance-id", ids, "Reservations")
    require(all(r.get("OwnerId") == config.account for r in rows), "Foreign reservation")
    found = [i for r in rows for i in r["Instances"]]
    require(sorted(i["InstanceId"] for i in found) == sorted(ids), "Missing state-owned instance")
    for item in found:
        name = records["instances"][item["InstanceId"]]
        prep.verify_tags(item.get("Tags"), config.tags(name))
        require(item["State"]["Name"] in ("running", "stopped"), "EC2 transition or missing instance; reconcile")
        mappings = item.get("BlockDeviceMappings", [])
        require(len(mappings) == 1 and mappings[0]["Ebs"]["VolumeId"] in records["volumes"]
                and records["volumes"][mappings[0]["Ebs"]["VolumeId"]] == name + "-root"
                and mappings[0]["Ebs"]["DeleteOnTermination"] is True, "Unexpected attached volume")
    return found


def bucket_keys(config, bucket):
    # A partial apply may have created only the bucket, not all controls.
    # Verify owner and lab tags before listing; never infer ownership from prefix.
    def call(operation, **extra):
        return deploy.cloud(config, "s3api", operation, Bucket=bucket, ExpectedBucketOwner=config.account, **extra)
    prep.verify_tags(call("get-bucket-tagging")["TagSet"], config.tags(bucket))
    require(call("get-bucket-location").get("LocationConstraint") in (None, "", "us-east-1"), "Bucket region mismatch")
    version = call("get-bucket-versioning")
    require(not version.get("Status") and not version.get("MFADelete"), "Unexpected bucket versioning")
    multipart = call("list-multipart-uploads")
    require(not multipart.get("Uploads") and not multipart.get("IsTruncated"), "Unexpected multipart uploads")
    response = call("list-objects-v2", MaxKeys=100)
    require(not response.get("IsTruncated"), "Unexpected bucket size")
    keys = sorted(row["Key"] for row in response.get("Contents", []))
    require(len(keys) == len(set(keys)) and len(keys) <= 100, "Unexpected object inventory")
    require(all(key in {"images/" + name for name in deploy.IMAGES}
                or re.fullmatch(r"artifacts/[0-9a-f]{40}/[0-9a-f]{64}\.jar", key) for key in keys),
            "Unexpected object key; do not delete")
    return keys


def verify_live(config, aws, records, require_stopped=True, require_detached=True):
    found = live_instances(aws, config, records)
    if require_stopped:
        require(all(i["State"]["Name"] == "stopped" for i in found),
                "Stop all state-owned instances before destruction")
    ops.no_active_sessions(config, list(records["instances"]))
    volumes = ec2_find(aws, "describe-volumes", "volume-id", list(records["volumes"]), "Volumes")
    require(sorted(v["VolumeId"] for v in volumes) == sorted(records["volumes"]), "Root volumes missing")
    for volume in volumes:
        prep.verify_tags(volume.get("Tags"), config.tags(records["volumes"][volume["VolumeId"]]))
    for address, ident in records["network"].items():
        operation, filter_key, collection, id_key, suffix = EC2_RESOURCES[address]
        rows = ec2_find(aws, operation, filter_key, [ident], collection)
        require(len(rows) == 1 and rows[0][id_key] == ident, "Network inventory mismatch")
        if "OwnerId" in rows[0]:
            require(rows[0]["OwnerId"] == config.account, "Network owner mismatch")
        prep.verify_tags(rows[0].get("Tags"), config.tags(config.name + suffix))
    for kind in records["tables"]:
        prep.verify_table(aws, config, kind, "productId" if kind == "products" else "orderId")
    if records["role"]:
        role = iam(config, "get-role", RoleName=records["role"])["Role"]
        require(role["Arn"] == f"arn:aws:iam::{config.account}:role/{records['role']}", "Role mismatch")
        prep.verify_tags(role.get("Tags"), config.tags(records["role"]))
    if records["profile"]:
        profile = iam(config, "get-instance-profile", InstanceProfileName=records["profile"])["InstanceProfile"]
        require(profile["Arn"] == f"arn:aws:iam::{config.account}:instance-profile/{records['profile']}",
                "Instance profile mismatch")
        tags = iam(config, "list-instance-profile-tags", InstanceProfileName=records["profile"])
        require(not tags.get("IsTruncated"), "Unexpected profile tag pagination")
        prep.verify_tags(tags["Tags"], config.tags(records["profile"]))
    if records["policy"]:
        policy = iam(config, "get-policy", PolicyArn=records["policy"])["Policy"]
        require(policy["Arn"] == records["policy"], "Policy ARN mismatch")
        if require_detached:
            require(policy["AttachmentCount"] == 0 and policy.get("PermissionsBoundaryUsageCount", 0) == 0,
                    "Detach the lab application policy before destruction")
        tags = iam(config, "list-policy-tags", PolicyArn=records["policy"])
        require(not tags.get("IsTruncated"), "Unexpected policy tag pagination")
        prep.verify_tags(tags["Tags"], config.tags(config.name + "-local-app"))
    return bucket_keys(config, records["bucket"]) if records["bucket"] else []


def markers(config):
    result = {}
    for name in MARKERS:
        path = config.directory / name
        if os.path.lexists(path):
            prep.private_path(path)
            result[name] = lab.sha(path)
    return result


def check_approval(config, args):
    lab.confirm(config, args.confirm)
    require(args.writers_stopped and args.evidence_backed_up and args.accept_data_loss,
            "Confirm stopped writers, private evidence backup and permanent lab data deletion")


def validate_destroy_plan(data, resources, inputs):
    require(str(data.get("format_version", "")).split(".")[0] == "1"
            and data.get("complete") is True and data.get("errored") is False,
            "Incomplete or errored destroy plan")
    # EC2 stop/start intentionally changes computed state and public address.
    # No other drift is allowed; live ownership and stopped-state checks are
    # still mandatory before planning and again before execution.
    for drift in data.get("resource_drift", []):
        address = drift.get("address")
        change = drift.get("change", {})
        before, after = change.get("before"), change.get("after")
        require(address in resources and address.startswith("aws_instance.app[")
                and drift.get("mode") == "managed" and change.get("actions") == ["update"]
                and isinstance(before, dict) and isinstance(after, dict)
                and before.get("id") == after.get("id") == resources[address]["id"]
                and after.get("instance_state") == "stopped"
                and not after.get("public_ip") and not after.get("public_dns"),
                "Unexpected state drift; reconcile before deletion")
        changed = {key for key in before.keys() | after.keys() if before.get(key) != after.get(key)}
        require(changed <= {"instance_state", "public_ip", "public_dns"},
                "Unexpected structural drift; reconcile before deletion")
    require({key: value["value"] for key, value in data["variables"].items()} == inputs,
            "Plan input mismatch")
    seen = set()
    for change in data["resource_changes"]:
        if change["mode"] == "data":
            require(change["address"] == "data.aws_ami.al2023", "Unexpected data source")
            continue
        address = change["address"]
        require(change["mode"] == "managed" and address in resources and address not in seen
                and change["change"]["actions"] == ["delete"]
                and change["change"]["before"]["id"] == resources[address]["id"],
                "Unexpected resource/action/ID in destroy plan")
        seen.add(address)
    require(seen == set(resources) and bool(seen), "Destroy plan must delete exactly the recorded resources")
    return len(seen)


def destroy_plan(config, args):
    check_approval(config, args)
    fingerprint = lab.configuration_fingerprint()
    with prep.lifecycle_lock(config) as state:
        marker_hashes = markers(config)
        require(not marker_hashes or args.recovery, "Explicit --recovery needed for outstanding markers")
        prep.verify_local_ports()
        aws = prep.Aws(config)
        lab.check_identity(aws, config)
        inputs = private_inputs(config)
        resources = state_resources(lab.tf_json("show", "-json", state))
        require(bool(resources), "No managed resources in state; use recover to inspect")
        records = identity_from_state(config, resources, inputs)
        keys = verify_live(config, aws, records)
        lab.backup_state(state, config.directory)
        lab.tf("init", "-reconfigure", "-input=false", "-lockfile=readonly", "-lock-timeout=30s",
               f"-backend-config=path={state}", timeout=240)
        directory = config.directory / "destroy-plans"
        lab.ensure_directory(directory)
        target = directory / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + secrets.token_hex(6))
        lab.ensure_directory(target)
        file = target / "review.tfplan"
        state_hash = lab.sha(state)
        inputs_hash = lab.sha(config.directory / "inputs.json")
        lab.tf("plan", "-destroy", "-input=false", "-lock-timeout=30s", "-detailed-exitcode", "-no-color",
               f"-var-file={config.directory / 'inputs.json'}", f"-out={file}", accepted=(0, 2), timeout=300)
        prep.private_path(file)
        count = validate_destroy_plan(lab.tf_json("show", "-json", file), resources, inputs)
        require(lab.sha(state) == state_hash and lab.configuration_fingerprint() == fingerprint
                and lab.sha(config.directory / "inputs.json") == inputs_hash, "Inputs changed during plan")
        lab.write_json(target / "manifest.json", {"identity": config.confirmation, "fingerprint": fingerprint,
                       "state_sha256": state_hash, "inputs_sha256": inputs_hash, "plan_sha256": lab.sha(file),
                       "records": records, "keys": keys, "markers": marker_hashes, "count": count})
        print(lab.tf("show", "-no-color", file))
        print(f"DESTROY_PLAN_SAVED {target.name} resources={count} objects={len(keys)}")
        for key in keys:
            print(f"DESTROY_OBJECT {key}")
        print(f"DESTROY_PLAN_SHA256 {lab.sha(file)}")
        print(f"DESTROY_MANIFEST_SHA256 {lab.sha(target / 'manifest.json')}")
        print("No resource or object deletion performed.")


def verify_destroy(config, state, args):
    require(re.fullmatch(PLAN_ID, args.plan_id or "") and re.fullmatch(HASH, args.approve_sha256 or ""),
            "Explicit destroy plan ID and SHA-256 required")
    directory = config.directory / "destroy-plans"
    target = directory / args.plan_id
    prep.private_path(directory, directory=True)
    prep.private_path(target, directory=True)
    file = target / "review.tfplan"
    prep.private_path(file)
    manifest_path = target / "manifest.json"
    prep.private_path(manifest_path)
    require(re.fullmatch(HASH, args.approve_manifest_sha256 or "")
            and lab.sha(manifest_path) == args.approve_manifest_sha256,
            "Reviewed destruction manifest hash mismatch")
    manifest = lab.load_json(manifest_path)
    require(manifest["identity"] == config.confirmation and manifest["fingerprint"] == lab.configuration_fingerprint(),
            "Destroy plan identity/configuration mismatch")
    require(manifest["state_sha256"] == lab.sha(state)
            and manifest["inputs_sha256"] == lab.sha(config.directory / "inputs.json")
            and manifest["plan_sha256"] == args.approve_sha256 == lab.sha(file),
            "Destroy plan/state/inputs changed")
    require(manifest["markers"] == markers(config), "Recovery markers changed")
    require(not manifest["markers"] or args.recovery, "Explicit --recovery required")
    inputs = private_inputs(config)
    resources = state_resources(lab.tf_json("show", "-json", state))
    records = identity_from_state(config, resources, inputs)
    require(records == manifest["records"] and validate_destroy_plan(
        lab.tf_json("show", "-json", file), resources, inputs) == manifest["count"], "Destroy inventory changed")
    return file, manifest, records


def empty_bucket(config, bucket, expected):
    require(bucket_keys(config, bucket) == expected, "Bucket object inventory changed since review")
    if expected:
        result = deploy.cloud(config, "s3api", "delete-objects", Bucket=bucket,
                              ExpectedBucketOwner=config.account,
                              Delete={"Objects": [{"Key": key} for key in expected], "Quiet": False})
        require(not result.get("Errors") and sorted(row["Key"] for row in result.get("Deleted", [])) == expected,
                "S3 object deletion incomplete; reconcile")
    require(not bucket_keys(config, bucket), "Bucket not empty")


def absence(config, aws, records):
    """Only successful listings count as absence, never generic CLI errors."""
    reservations = ec2_find(aws, "describe-instances", "instance-id",
                            list(records["instances"]), "Reservations")
    require(all(r.get("OwnerId") == config.account for r in reservations), "Unexpected reservation owner")
    require(all(i["State"]["Name"] == "terminated" and not i.get("PublicIpAddress")
                for r in reservations for i in r["Instances"]), "Instances/public addresses remain")
    require(not ec2_find(aws, "describe-volumes", "volume-id", list(records["volumes"]), "Volumes"),
            "Root volumes remain")
    for address, ident in records["network"].items():
        operation, filter_key, collection, _, _ = EC2_RESOURCES[address]
        require(not ec2_find(aws, operation, filter_key, [ident], collection), "Network resource remains")
    # Read-only collision checks include named tables, S3 bucket prefix, role,
    # profile, policy, VPC and instance names. They never delete tag matches.
    lab.check_initial_collisions(aws, config)
    # Additional orphan check for EBS tagged to this lab. No tag-based deletion.
    for name in (config.name + "-app-01-root", config.name + "-app-02-root"):
        response = aws("ec2", "describe-volumes", Filters=[{"Name": "tag:Name", "Values": [name]}])
        require(not response.get("Volumes") and not response.get("NextToken"), "Tagged volume remains")


def destroy(config, args):
    check_approval(config, args)
    with prep.lifecycle_lock(config) as state:
        prep.verify_local_ports()
        aws = prep.Aws(config)
        lab.check_identity(aws, config)
        file, manifest, records = verify_destroy(config, state, args)
        require(verify_live(config, aws, records) == manifest["keys"], "Live inventory changed")
        lab.tf("init", "-reconfigure", "-input=false", "-lockfile=readonly", "-lock-timeout=30s",
               f"-backend-config=path={state}", timeout=240)
        file, manifest, records = verify_destroy(config, state, args)
        require(verify_live(config, aws, records) == manifest["keys"], "Live inventory changed")
        lab.backup_state(state, config.directory)
        # Preserve the old markers, including any interrupted experiment, in a
        # private recovery record before replacing the lifecycle marker.
        history = config.directory / "recovery"
        lab.ensure_directory(history)
        target = history / ("destroy-" + args.plan_id)
        require(not os.path.lexists(target), "Destroy attempt already recorded; reconcile and replan")
        lab.ensure_directory(target)
        for name in markers(config):
            lab.write_json(target / (name + ".json"),
                           {"content": (config.directory / name).read_text(encoding="utf-8")})
        lab.write_json(target / "inventory.json", records)
        marker = config.directory / "lifecycle-in-progress"
        lab.write_json(marker, {"operation": "destroy", "plan_id": args.plan_id,
                               "inventory": str(target / "inventory.json"), "started_at_utc": timestamp()})
        try:
            if records["bucket"]:
                empty_bucket(config, records["bucket"], manifest["keys"])
            lab.tf("apply", "-input=false", "-lock-timeout=30s", "-no-color", file, timeout=900)
            require(not state_resources(lab.tf_json("show", "-json", state)), "Managed state not empty")
            # Bounded read-only polling to allow EC2 eventual consistency.
            deadline = time.monotonic() + 180
            while True:
                try:
                    absence(config, aws, records)
                    break
                except prep.Refusal:
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(10)
            lab.write_json(config.directory / "destroyed.json", {"verified_at_utc": timestamp(),
                           "inventory": records, "plan_id": args.plan_id})
        finally:
            lab.backup_state(state, config.directory)
        for name in MARKERS:
            path = config.directory / name
            if path.exists():
                path.unlink()
        print("LAB_DESTROYED verified state empty and recorded resources absent; check billing later")


def recover(config, args):
    lab.confirm(config, args.confirm)
    with prep.lifecycle_lock(config, allow_missing=True) as state:
        aws = prep.Aws(config)
        lab.check_identity(aws, config)
        current = markers(config)
        print("RECOVERY_MARKERS " + (",".join(current) or "none"))
        if not state.exists():
            require(not args.stop and not args.ack_matrix, "Missing state; restore/reconcile before mutation")
            print("RECOVERY missing state; inspect private backups and AWS console, do not recreate")
            return
        values = private_inputs(config)
        resources = state_resources(lab.tf_json("show", "-json", state))
        records = identity_from_state(config, resources, values)
        print(f"RECOVERY_INVENTORY resources={len(resources)} instances={len(records['instances'])} tables={len(records['tables'])}")
        if not args.stop and not args.ack_matrix:
            # Print only exact state identities, not full state or credentials.
            print(json.dumps(records, indent=2, sort_keys=True))
            print("Inspect recorded resources and SSM commands; no marker changed")
            history = config.directory / "recovery"
            if history.is_dir():
                prep.private_path(history, directory=True)
                for prior in sorted(history.glob("destroy-*/inventory.json")):
                    prep.private_path(prior.parent, directory=True)
                    print("PREVIOUS_DESTROY_INVENTORY " + prior.parent.name + " " + json.dumps(lab.load_json(prior), sort_keys=True))
            return
        require(args.writers_stopped and args.evidence_backed_up and bool(current),
                "Explicit recovery acknowledgment, stopped writers and evidence backup required")
        prep.verify_local_ports()
        if args.stop:
            # Emergency cost containment only. Stop verified EC2s, even if
            # bootstrap never succeeded; do not pretend service shutdown passed.
            found = live_instances(aws, config, records)
            ids = list(records["instances"])
            require(bool(ids), "No state-owned EC2 instances")
            ops.no_active_sessions(config, ids)
            running = [i["InstanceId"] for i in found if i["State"]["Name"] == "running"]
            lab.backup_state(state, config.directory)
            try:
                if running:
                    aws("ec2", "stop-instances", InstanceIds=running)
                deadline = time.monotonic() + 300
                while time.monotonic() < deadline:
                    rows = ec2_find(aws, "describe-instances", "instance-id", ids, "Reservations")
                    require(all(r.get("OwnerId") == config.account for r in rows), "Foreign reservation")
                    hosts = [i for r in rows for i in r["Instances"]]
                    require(sorted(i["InstanceId"] for i in hosts) == sorted(ids), "Instance inventory changed")
                    require(all(i["State"]["Name"] in ("running", "stopping", "stopped") for i in hosts),
                            "Unexpected instance transition")
                    if all(i["State"]["Name"] == "stopped" for i in hosts):
                        print("RECOVERY_STOPPED EC2s stopped; markers retained; storage charges remain")
                        return
                    time.sleep(5)
                raise prep.Refusal("Recovery stop timeout")
            finally:
                lab.backup_state(state, config.directory)
        else:
            require(set(current) == {"matrix-in-progress"}, "Lifecycle failures must be reconciled separately")
            require(set(resources) == lab.ADDRESSES, "Matrix acknowledgment requires complete lab")
            verify_live(config, aws, records, require_detached=False)
            snapshot = prep.snapshot(aws, config)
            # Preserve marker and persisted state snapshot before explicit
            # acknowledgment. Never change inventory here.
            history = config.directory / "recovery"
            lab.ensure_directory(history)
            target = history / ("matrix-" + secrets.token_hex(8) + ".json")
            lab.write_json(target, {"acknowledged_at_utc": timestamp(),
                           "marker": (config.directory / "matrix-in-progress").read_text(encoding="utf-8"),
                           "snapshot": snapshot})
            (config.directory / "matrix-in-progress").unlink()
            print("MATRIX_RECOVERY_ACKNOWLEDGED snapshot retained; no reset performed")


def add_commands(subs):
    for name in ("destroy-plan", "destroy"):
        cmd = subs.add_parser(name)
        cmd.add_argument("--confirm", required=True)
        cmd.add_argument("--writers-stopped", action="store_true")
        cmd.add_argument("--evidence-backed-up", action="store_true")
        cmd.add_argument("--accept-data-loss", action="store_true")
        cmd.add_argument("--recovery", action="store_true")
        if name == "destroy":
            cmd.add_argument("--plan-id", required=True)
            cmd.add_argument("--approve-sha256", required=True)
            cmd.add_argument("--approve-manifest-sha256", required=True)
    cmd = subs.add_parser("recover")
    cmd.add_argument("--confirm", required=True)
    modes = cmd.add_mutually_exclusive_group()
    modes.add_argument("--stop", action="store_true")
    modes.add_argument("--ack-matrix", action="store_true")
    cmd.add_argument("--writers-stopped", action="store_true")
    cmd.add_argument("--evidence-backed-up", action="store_true")
