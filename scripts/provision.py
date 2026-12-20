"""Stage 8B. Python 3.12 + AWS CLI v2. Reads only unless explicitly armed."""

import argparse
from ipaddress import ip_network
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / "secrets" / "stage-8b"
CONFIG = LOCAL / "target.json"
LEDGER = LOCAL / "resources.jsonl"
PROJECT = "team-data-hub"
PROFILE = PROJECT + "-provision"
RUNTIME = PROJECT + "-runtime"
REGION = "ap-south-2"
AMI = "ami-013f91d7f79da8fd1"
VERSION = "17.12"
GROUP = "/team-data-hub/app"
PRIVATE = {"a": "172.31.48.0/24", "b": "172.31.49.0/24"}
CONFIRM = "CREATE-team-data-hub-ap-south-2"
TEMPLATES = ("runtime", "runtime-trust", "assume-provision", "provision-trust",
             "provision-network", "provision-services", "rds-first-use")


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def aws(service, operation, *, profile=PROFILE, write=False, missing=None, **data):
    read = operation.startswith(("get-", "describe-"))
    require(read != write and (read or profile == PROFILE), "Invalid API mode")
    cmd = ["aws", service, operation, "--profile", profile, "--region", REGION,
           "--output", "json", "--no-cli-pager", "--no-cli-auto-prompt",
           "--cli-connect-timeout", "10", "--cli-read-timeout", "45"]
    if data:
        cmd.extend(["--cli-input-json", json.dumps(data, separators=(",", ":"))])
    # Keep the initial MFA prompt visible. Never request credential exports.
    result = subprocess.run(
        cmd, stdout=subprocess.PIPE, text=True, encoding="utf-8", timeout=150,
        stderr=None if service == "sts" else subprocess.PIPE,
        env={**os.environ, "AWS_MAX_ATTEMPTS": "1" if write else "3",
             "AWS_IGNORE_CONFIGURED_ENDPOINT_URLS": "true", "AWS_CLI_FILE_ENCODING": "UTF-8"},
    )
    if result.returncode:
        match = re.search(r"\(([\w.]+)\) when calling", result.stderr or "")
        code = match[1] if match else "CLI error"
        if missing and code == missing:
            return None
        raise RuntimeError(f"{service} {operation} failed ({code}). Check profile, MFA and IAM.")
    return json.loads(result.stdout) if result.stdout.strip() else {}


def render():
    """Rebuild private Console copies from the source user, never from a role."""
    identity = aws("sts", "get-caller-identity", profile=PROJECT)
    account = identity["Account"]
    user = identity["Arn"].removeprefix(f"arn:aws:iam::{account}:user/")
    require(user == "team-data-hub-deployer", "Unexpected provisioning user")
    rows = aws("ec2", "describe-subnets", profile=PROJECT, Filters=[
        {"Name": "availability-zone", "Values": [REGION + "a"]},
        {"Name": "default-for-az", "Values": ["true"]},
    ])["Subnets"]
    require(len(rows) == 1 and rows[0]["MapPublicIpOnLaunch"], "Check default public subnet")
    target = dict(ACCOUNT_ID=account, PROVISIONER_USER=user, AMI_ID=AMI,
                  PUBLIC_SUBNET_ID=rows[0]["SubnetId"], VPC_ID=rows[0]["VpcId"])
    check_image(PROJECT)
    LOCAL.mkdir(parents=True, exist_ok=True)
    if CONFIG.exists():
        require(target == json.loads(CONFIG.read_text()), "Target changed. Review manually.")
    CONFIG.write_text(json.dumps(target, indent=2) + "\n")
    for name in TEMPLATES:
        template = ROOT / "docs" / "stage-8a" / (name + ".json")
        policy = template.read_text()
        for key, value in target.items():
            policy = policy.replace(key, value)
        json.loads(policy)
        (LOCAL / template.name).write_text(policy)
    print("Rendered local policies in secrets/stage-8b. AWS reads only.")


def check_image(profile):
    images = aws("ec2", "describe-images", profile=profile,
                 Owners=["amazon"], ImageIds=[AMI])["Images"]
    require(len(images) == 1 and images[0]["State"] == "available"
            and images[0]["Architecture"] == "x86_64"
            and images[0]["RootDeviceName"] == "/dev/xvda", "Check pinned AL2023 AMI")


def project_tag(row):
    return any(t["Key"] == "Project" and t["Value"] == PROJECT for t in row.get("Tags", []))


def preflight(target):
    require(not LEDGER.exists(), "Existing deployment ledger. Reconcile before retrying.")
    account, vpc, public = (target[k] for k in ("ACCOUNT_ID", "VPC_ID", "PUBLIC_SUBNET_ID"))
    require(target["AMI_ID"] == AMI, "Recheck image and provisioning policy")
    who = aws("sts", "get-caller-identity")
    require(who["Arn"].startswith(f"arn:aws:sts::{account}:assumed-role/{PROFILE}/"),
            "Wrong account or role")
    profile = aws("iam", "get-instance-profile", InstanceProfileName=RUNTIME)["InstanceProfile"]
    require([r["Arn"] for r in profile["Roles"]] == [f"arn:aws:iam::{account}:role/{RUNTIME}"],
            "Runtime instance profile mismatch")
    check_image(PROFILE)
    for attr in ("enableDnsSupport", "enableDnsHostnames"):
        result = aws("ec2", "describe-vpc-attribute", VpcId=vpc, Attribute=attr)
        require(result[attr[0].upper() + attr[1:]]["Value"], f"Missing {attr}")
    filters = [{"Name": "vpc-id", "Values": [vpc]}]
    subnets = aws("ec2", "describe-subnets", Filters=filters)["Subnets"]
    require(any(s["SubnetId"] == public and s["AvailabilityZone"] == REGION + "a"
                and s["AvailableIpAddressCount"] and s["MapPublicIpOnLaunch"] for s in subnets),
            "Public subnet changed or full")
    for subnet in subnets:
        require(not any(ip_network(subnet["CidrBlock"]).overlaps(ip_network(c))
                        for c in PRIVATE.values()), "Database subnet overlap")
    tables = aws("ec2", "describe-route-tables", Filters=filters)["RouteTables"]
    explicit = [t for t in tables if any(a.get("SubnetId") == public for a in t["Associations"])]
    routes = explicit or [t for t in tables if any(a["Main"] for a in t["Associations"])]
    require(len(routes) == 1 and any(r.get("DestinationCidrBlock") == "0.0.0.0/0"
            and r.get("GatewayId", "").startswith("igw-") and r["State"] == "active"
            for r in routes[0]["Routes"]), "Public internet route missing")
    groups = aws("ec2", "describe-security-groups", Filters=filters)["SecurityGroups"]
    require(not any(project_tag(row) for row in tables + groups + subnets)
            and not any(g["GroupName"] in (PROJECT+"-web", PROJECT+"-db") for g in groups),
            "Existing project network resources")
    found = aws("ec2", "describe-instances", Filters=[
        {"Name": "tag:Project", "Values": [PROJECT]},
        {"Name": "instance-state-name", "Values": ["pending", "running", "stopped",
                                                     "stopping", "shutting-down"]}])
    require(not found["Reservations"], "Project instance exists")
    require(aws("ec2", "describe-instance-type-offerings", LocationType="availability-zone",
                Filters=[{"Name": "location", "Values": [REGION+"a"]},
                         {"Name": "instance-type", "Values": ["t3.small"]}])
            ["InstanceTypeOfferings"], "EC2 type unavailable")
    offers = aws("rds", "describe-orderable-db-instance-options", Engine="postgres",
                 EngineVersion=VERSION, DBInstanceClass="db.t4g.micro")["OrderableDBInstanceOptions"]
    require(any(o["StorageType"] == "gp3" and o["SupportsStorageEncryption"]
                and o["MinStorageSize"] <= 20 and {REGION+z for z in PRIVATE}
                <= {a["Name"] for a in o["AvailabilityZones"]} for o in offers),
            "RDS engine, zones or encrypted storage unavailable")
    require(aws("rds", "describe-db-instances", DBInstanceIdentifier=PROJECT,
                missing="DBInstanceNotFound") is None, "DB already exists")
    require(aws("rds", "describe-db-subnet-groups", DBSubnetGroupName=PROJECT,
                missing="DBSubnetGroupNotFoundFault") is None, "DB subnet group exists")
    logs = aws("logs", "describe-log-groups", logGroupNamePrefix=GROUP)["logGroups"]
    require(not any(g["logGroupName"] == GROUP for g in logs), "Log group exists")
    print("Read-only checks passed. Write permissions and capacity remain untested.")


def tags(name):
    return [{"Key": "Project", "Value": PROJECT}, {"Key": "Name", "Value": name}]


def spec(kind, name):
    return {"ResourceType": kind, "Tags": tags(name)}


def rule(port, peer=None):
    source = ({"UserIdGroupPairs": [{"GroupId": peer}]} if peer
              else {"IpRanges": [{"CidrIp": "0.0.0.0/0"}]})
    return {"IpProtocol": "tcp", "FromPort": port, "ToPort": port, **source}


def apply(target):
    """One-shot provisioning. Record each attempted mutation before sending it."""
    vpc = target["VPC_ID"]
    token = str(uuid4())
    with LEDGER.open("x", encoding="utf-8") as file:
        file.write(json.dumps({"target": target, "launch_token": token}) + "\n")

    def record(**event):
        with LEDGER.open("a", encoding="utf-8") as file:
            file.write(json.dumps(event) + "\n")

    def create(service, op, path="", **data):
        print(f"Requesting {service} {op}", flush=True)
        record(request=op)
        result = aws(service, op, write=True, **data)
        if path:
            for part in path.split("."):
                result = result[int(part) if part.isdigit() else part]
            record(created=op, identifier=result)
            return result
        record(completed=op)

    table = create("ec2", "create-route-table", "RouteTable.RouteTableId", VpcId=vpc,
                   TagSpecifications=[spec("route-table", PROJECT+"-private")])
    private = []
    for zone, cidr in PRIVATE.items():
        subnet = create("ec2", "create-subnet", "Subnet.SubnetId", VpcId=vpc,
                        AvailabilityZone=REGION+zone, CidrBlock=cidr,
                        TagSpecifications=[spec("subnet", PROJECT+"-db-"+zone)])
        create("ec2", "associate-route-table", "AssociationId", SubnetId=subnet,
               RouteTableId=table)
        private.append(subnet)
    route = aws("ec2", "describe-route-tables", RouteTableIds=[table])["RouteTables"][0]
    require({a.get("SubnetId") for a in route["Associations"]} == set(private)
            and all(r.get("GatewayId") == "local" for r in route["Routes"]),
            "Private route verification failed")
    subnets = aws("ec2", "describe-subnets", SubnetIds=private)["Subnets"]
    require(len(subnets) == 2 and all(not s["MapPublicIpOnLaunch"] for s in subnets),
            "Private subnet verification failed")

    def new_group(name):
        group = create("ec2", "create-security-group", "GroupId", VpcId=vpc,
                       GroupName=name, Description=name,
                       TagSpecifications=[spec("security-group", name)])
        current = aws("ec2", "describe-security-groups", GroupIds=[group])["SecurityGroups"][0]
        for permission in current["IpPermissionsEgress"]:
            require(permission["IpProtocol"] == "-1", "Unexpected initial egress")
            for field in ("IpRanges", "Ipv6Ranges"):
                if permission.get(field):
                    create("ec2", "revoke-security-group-egress", GroupId=group,
                           IpPermissions=[{"IpProtocol": "-1", field: permission[field]}])
        return group

    web = new_group(PROJECT+"-web")
    db = new_group(PROJECT+"-db")
    create("ec2", "authorize-security-group-ingress", GroupId=web,
           IpPermissions=[rule(80), rule(443)])
    create("ec2", "authorize-security-group-egress", GroupId=web,
           IpPermissions=[rule(443), rule(5432, db)])
    create("ec2", "authorize-security-group-ingress", GroupId=db,
           IpPermissions=[rule(5432, web)])
    groups = aws("ec2", "describe-security-groups", GroupIds=[web, db])["SecurityGroups"]
    require(len(groups) == 2 and all(
        len(g["IpPermissionsEgress"]) == (2 if g["GroupId"] == web else 0)
        and all(p["IpProtocol"] == "tcp" for p in g["IpPermissionsEgress"])
        for g in groups), "Unexpected egress. Inspect groups before proceeding.")

    create("rds", "create-db-subnet-group", "DBSubnetGroup.DBSubnetGroupName",
           DBSubnetGroupName=PROJECT, DBSubnetGroupDescription=PROJECT,
           SubnetIds=private, Tags=tags(PROJECT))
    create("logs", "create-log-group", logGroupName=GROUP, tags={"Project": PROJECT})
    create("logs", "put-retention-policy", logGroupName=GROUP, retentionInDays=7)
    launch = dict(
        ImageId=AMI, InstanceType="t3.small", MinCount=1, MaxCount=1, ClientToken=token,
        IamInstanceProfile={"Name": RUNTIME}, CreditSpecification={"CpuCredits": "standard"},
        MetadataOptions={"HttpTokens": "required", "HttpPutResponseHopLimit": 1},
        NetworkInterfaces=[{"DeviceIndex": 0, "SubnetId": target["PUBLIC_SUBNET_ID"],
                            "Groups": [web], "AssociatePublicIpAddress": True,
                            "DeleteOnTermination": True}],
        BlockDeviceMappings=[{"DeviceName": "/dev/xvda", "Ebs": {
            "VolumeSize": 16, "VolumeType": "gp3", "Encrypted": True,
            "DeleteOnTermination": True}}],
        TagSpecifications=[spec(kind, PROJECT+"-web")
                           for kind in ("instance", "volume", "network-interface")],
    )
    # EC2 supports a permission probe once the actual group exists. RDS does not.
    require(aws("ec2", "run-instances", write=True, DryRun=True,
                missing="DryRunOperation", **launch) is None, "Unexpected dry-run response")
    create("rds", "create-db-instance", "DBInstance.DBInstanceIdentifier",
           DBInstanceIdentifier=PROJECT, DBName="team_data_hub", Engine="postgres",
           EngineVersion=VERSION, DBInstanceClass="db.t4g.micro", AllocatedStorage=20,
           StorageType="gp3", StorageEncrypted=True, AvailabilityZone=REGION+"a",
           DBSubnetGroupName=PROJECT, VpcSecurityGroupIds=[db], PubliclyAccessible=False,
           MultiAZ=False, BackupRetentionPeriod=1, MasterUsername="tdh_owner",
           ManageMasterUserPassword=True, Tags=tags(PROJECT))
    instance = create("ec2", "run-instances", "Instances.0.InstanceId", **launch)
    print("Creation requested. Charges may now accrue. Checking readiness.")
    for _ in range(60):
        server = aws("ec2", "describe-instances", InstanceIds=[instance])
        host = server["Reservations"][0]["Instances"][0]
        database = aws("rds", "describe-db-instances", DBInstanceIdentifier=PROJECT)["DBInstances"][0]
        require(host["State"]["Name"] in ("pending", "running")
                and database["DBInstanceStatus"] not in ("failed", "incompatible-network",
                                                        "incompatible-parameters", "storage-full"),
                "Resource creation failed")
        if host["State"]["Name"] == "running" and database["DBInstanceStatus"] == "available":
            require(database["StorageEncrypted"] and not database["PubliclyAccessible"]
                    and not database["MultiAZ"] and host["MetadataOptions"]["HttpTokens"] == "required"
                    and host.get("PublicIpAddress"), "Unexpected deployed configuration")
            record(ready=True)
            print("Infrastructure available. Verify in Console. No app, DNS or schema installed.")
            return
        time.sleep(30)
    raise RuntimeError("Readiness timeout. Resources may still be creating.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--render", action="store_true", help="Rebuild private IAM copies only")
    mode.add_argument("--apply", action="store_true", help="Create billable resources")
    parser.add_argument("--confirm")
    args = parser.parse_args()
    if args.render:
        render()
        return
    if args.apply:
        require(args.confirm == CONFIRM, "Missing exact charge acknowledgement")
    require(CONFIG.is_file(), "Run --render first")
    target = json.loads(CONFIG.read_text())
    preflight(target)
    if args.apply:
        apply(target)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, KeyError, IndexError,
            subprocess.SubprocessError, KeyboardInterrupt) as error:
        print(f"Stopped: {error}", file=sys.stderr)
        if LEDGER.exists():
            print("Inspect secrets/stage-8b/resources.jsonl and AWS immediately. "
                  "Partial resources can incur charges. Do not retry blindly.", file=sys.stderr)
        sys.exit(1)
