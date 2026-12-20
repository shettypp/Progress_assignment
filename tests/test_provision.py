"""All AWS operations are intercepted. No credentials, network or database."""

import json
import sys

import pytest

from scripts import provision as p


TARGET = dict(ACCOUNT_ID="demo", PUBLIC_SUBNET_ID="public", VPC_ID="vpc", AMI_ID=p.AMI)


@pytest.fixture
def sandbox(monkeypatch, tmp_path):
    monkeypatch.setattr(p, "LEDGER", tmp_path / "resources.jsonl")
    monkeypatch.setattr(p, "CONFIG", tmp_path / "target.json")
    p.CONFIG.write_text(json.dumps(TARGET))
    monkeypatch.setattr(sys, "argv", ["provision.py"])
    monkeypatch.setattr(p.subprocess, "run", lambda *a, **kw: pytest.fail("Unexpected subprocess"))
    calls = []

    def fake(service, op, **args):
        calls.append((service, op, args))
        if op == "get-caller-identity":
            return {"Arn": "arn:aws:sts::demo:assumed-role/team-data-hub-provision/test"}
        if op == "get-instance-profile":
            return {"InstanceProfile": {"Roles": [{"Arn": "arn:aws:iam::demo:role/" + p.RUNTIME}]}}
        if op == "describe-images":
            return {"Images": [dict(State="available", Architecture="x86_64", RootDeviceName="/dev/xvda")]}
        if op == "describe-vpc-attribute":
            return {"EnableDnsSupport": {"Value": True}, "EnableDnsHostnames": {"Value": True}}
        if op == "describe-subnets":
            if "SubnetIds" in args:
                return {"Subnets": [{"MapPublicIpOnLaunch": False}] * 2}
            return {"Subnets": [dict(SubnetId="public", CidrBlock="172.31.0.0/20",
                                     OwnerId="demo", VpcId="vpc", State="available",
                                     MapPublicIpOnLaunch=True, AvailabilityZone=p.REGION+"a",
                                     AvailableIpAddressCount=99)]}
        if op == "describe-route-tables":
            if "RouteTableIds" in args:
                return {"RouteTables": [dict(Associations=[dict(SubnetId=z) for z in p.PRIVATE],
                                             Routes=[dict(GatewayId="local")])]}
            return {"RouteTables": [dict(Associations=[dict(Main=True)], Routes=[
                dict(DestinationCidrBlock="0.0.0.0/0", State="active", GatewayId="igw-demo")])]}
        if op == "describe-security-groups":
            ids = args.get("GroupIds", [])
            if len(ids) == 1:
                rules = [{"IpProtocol": "-1", "IpRanges": [{"CidrIp": "0.0.0.0/0"}]}]
                return {"SecurityGroups": [dict(IpPermissionsEgress=rules)]}
            return {"SecurityGroups": [dict(GroupId=g, IpPermissionsEgress=(
                [p.rule(443), p.rule(5432, "db")] if g.endswith("-web") else [])) for g in ids]}
        if op == "describe-instances":
            hosts = [dict(State=dict(Name="running"), MetadataOptions=dict(HttpTokens="required"),
                          PublicIpAddress="192.0.2.1")]
            return {"Reservations": [{"Instances": hosts}] if "InstanceIds" in args else []}
        if op == "describe-instance-type-offerings":
            return {"InstanceTypeOfferings": [{}]}
        if op == "describe-orderable-db-instance-options":
            return {"OrderableDBInstanceOptions": [dict(StorageType="gp3", SupportsStorageEncryption=True,
                MinStorageSize=20, AvailabilityZones=[dict(Name=p.REGION+z) for z in p.PRIVATE])]}
        if op == "describe-db-instances" and "missing" not in args:
            return {"DBInstances": [dict(DBInstanceStatus="available", StorageEncrypted=True,
                                         MultiAZ=False, PubliclyAccessible=False)]}
        if op in ("describe-db-instances", "describe-db-subnet-groups"):
            return None
        if op == "describe-log-groups":
            return {"logGroups": []}
        assert args["write"]
        if op == "create-route-table":
            return {"RouteTable": {"RouteTableId": "private"}}
        if op == "create-subnet":
            return {"Subnet": {"SubnetId": args["AvailabilityZone"][-1]}}
        if op == "associate-route-table":
            return {"AssociationId": "assoc-" + args["SubnetId"]}
        if op == "create-security-group":
            return {"GroupId": args["GroupName"]}
        if op == "create-db-subnet-group":
            return {"DBSubnetGroup": {"DBSubnetGroupName": p.PROJECT}}
        if op == "create-db-instance":
            return {"DBInstance": {"DBInstanceIdentifier": p.PROJECT}}
        if op == "run-instances":
            return None if args.get("DryRun") else {"Instances": [{"InstanceId": "host"}]}
        assert op in ("authorize-security-group-ingress", "authorize-security-group-egress",
                      "revoke-security-group-egress", "create-log-group", "put-retention-policy")
        return {}

    monkeypatch.setattr(p, "aws", fake)
    return calls


def test_default_read_only(sandbox):
    p.main()
    assert all(op.startswith(("get-", "describe-")) for _, op, _ in sandbox)
    assert not p.LEDGER.exists()


def test_apply_requires_confirmation(sandbox, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["provision.py", "--apply"])
    with pytest.raises(RuntimeError, match="acknowledgement"):
        p.main()
    assert not sandbox


def test_wrong_account_denied(sandbox):
    with pytest.raises(RuntimeError, match="Wrong account"):
        p.preflight({**TARGET, "ACCOUNT_ID": "other"})
    assert len(sandbox) == 1


def test_launch_configuration_and_duplicate_guard(sandbox, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["provision.py", "--apply", "--confirm", p.CONFIRM])
    p.main()
    launches = [a for _, op, a in sandbox if op == "run-instances"]
    assert len(launches) == 2 and launches[0]["DryRun"] and "DryRun" not in launches[1]
    assert launches[1]["BlockDeviceMappings"][0]["Ebs"]["Encrypted"]
    assert launches[1]["MaxCount"] == 1 and "KeyName" not in launches[1]
    db = next(a for _, op, a in sandbox if op == "create-db-instance")
    assert db["StorageEncrypted"] and not db["PubliclyAccessible"] and not db["MultiAZ"]
    assert db["ManageMasterUserPassword"] and "MasterUserPassword" not in db
    assert "ready" in p.LEDGER.read_text()
    with pytest.raises(RuntimeError, match="ledger"):
        p.main()


def test_partial_failure_stops(sandbox, monkeypatch):
    original = p.aws

    def fail(service, op, **args):
        if op == "run-instances" and args.get("DryRun"):
            raise RuntimeError("denied")
        return original(service, op, **args)

    monkeypatch.setattr(p, "aws", fail)
    with pytest.raises(RuntimeError, match="denied"):
        p.apply(TARGET)
    assert "create-subnet" in p.LEDGER.read_text()
    assert not any(op == "create-db-instance" for _, op, _ in sandbox)


def test_production_init_excludes_fixtures():
    sql = (p.ROOT / "sql" / "initialize_production.sql").read_text().lower()
    assert "002_seed" not in sql and "insert into users" not in sql
    assert sql.index("001_schema") < sql.index("insert into providers") < sql.index("003_inactive")
    assert all(key in sql for key in ("github-rest", "pypi-stats", "hacker-news-algolia"))


@pytest.fixture
def interrupted(sandbox, monkeypatch):
    """Simulate the original failure, then serve the matching network reads."""
    original = p.aws

    def interrupt(service, op, **args):
        if op == "create-db-subnet-group":
            raise RuntimeError("Missing necessary credentials")
        return original(service, op, **args)

    monkeypatch.setattr(p, "aws", interrupt)
    with pytest.raises(RuntimeError, match="Missing necessary credentials"):
        p.apply(TARGET)
    sandbox.clear()
    monkeypatch.setattr(sys, "argv", ["provision.py", "--recover"])
    owner = dict(OwnerId="demo", VpcId="vpc")
    subnets = [dict(**owner, SubnetId=z, AvailabilityZone=p.REGION+z, State="available",
                    CidrBlock=cidr, MapPublicIpOnLaunch=False, AvailableIpAddressCount=251,
                    Tags=p.tags(p.PROJECT+"-db-"+z)) for z, cidr in p.PRIVATE.items()]
    table = dict(**owner, RouteTableId="private", Tags=p.tags(p.PROJECT+"-private"),
                 Associations=[dict(SubnetId=z, Main=False, RouteTableAssociationId="assoc-"+z,
                                    AssociationState={"State": "associated"}) for z in p.PRIVATE],
                 Routes=[dict(DestinationCidrBlock="172.31.0.0/16", State="active", GatewayId="local")])
    web, db = p.PROJECT+"-web", p.PROJECT+"-db"

    def peer(gid):
        r = p.rule(5432, gid)
        r["UserIdGroupPairs"][0]["UserId"] = "demo"
        return r

    groups = [dict(**owner, GroupId=web, GroupName=web, Tags=p.tags(web),
                   IpPermissions=[p.rule(443), p.rule(80)], IpPermissionsEgress=[peer(db), p.rule(443)]),
              dict(**owner, GroupId=db, GroupName=db, Tags=p.tags(db),
                   IpPermissions=[peer(web)], IpPermissionsEgress=[])]
    inventory = {"Subnets": subnets, "RouteTables": [table], "SecurityGroups": groups}

    def resumed(service, op, **args):
        if op == "describe-db-subnet-groups" and "missing" not in args:
            return {"DBSubnetGroups": [dict(VpcId="vpc", DBSubnetGroupName=p.PROJECT,
                                            SubnetGroupStatus="Complete",
                                            Subnets=[dict(SubnetIdentifier=z) for z in p.PRIVATE])]}
        result = original(service, op, **args)
        for key, rows in inventory.items():
            if result and key in result:
                result[key].extend(rows)
        return result

    monkeypatch.setattr(p, "aws", resumed)
    return inventory


def test_recovery_read_only_then_confirmed(interrupted, sandbox, monkeypatch):
    saved = p.LEDGER.read_bytes()
    p.main()
    assert not any(args.get("write") for _, _, args in sandbox)
    assert not p.recovery_ledger().exists()
    monkeypatch.setattr(sys, "argv", ["provision.py", "--recover", "--confirm", p.RECOVER])
    p.main()
    writes = [(op, args) for _, op, args in sandbox if args.get("write")]
    assert [op for op, _ in writes] == ["create-db-subnet-group", "create-log-group",
        "put-retention-policy", "run-instances", "create-db-instance", "run-instances"]
    assert writes[0][1]["SubnetIds"] == ["a", "b"]
    assert writes[-1][1]["ClientToken"] == json.loads(saved.splitlines()[0])["launch_token"]
    assert p.LEDGER.read_bytes() == saved
    with pytest.raises(RuntimeError, match="already attempted"):
        p.main()


@pytest.mark.parametrize("resource,field,value", [
    ("Subnets", "SubnetId", "other"), ("Subnets", "VpcId", "other"),
    ("Subnets", "AvailabilityZone", p.REGION+"b"), ("Subnets", "MapPublicIpOnLaunch", True),
    ("RouteTables", "Associations", []), ("RouteTables", "Routes", [{"GatewayId": "igw"}]),
    ("SecurityGroups", "Tags", []), ("SecurityGroups", "OwnerId", "other"),
    ("SecurityGroups", "IpPermissions", [p.rule(22)]),
    ("SecurityGroups", "IpPermissionsEgress", [p.rule(5432)]),
])
def test_network_drift_blocks_recovery(interrupted, sandbox, monkeypatch, resource, field, value):
    interrupted[resource][0][field] = value
    monkeypatch.setattr(sys, "argv", ["provision.py", "--recover", "--confirm", p.RECOVER])
    with pytest.raises(RuntimeError):
        p.main()
    assert not any(a.get("write") for _, _, a in sandbox)
    assert not p.recovery_ledger().exists()


@pytest.mark.parametrize("op,existing,blocked", [
    ("describe-db-subnet-groups", {"DBSubnetGroups": [{}]}, "create-db-subnet-group"),
    ("describe-log-groups", {"logGroups": [{"logGroupName": p.GROUP}]}, "create-log-group"),
    ("describe-db-instances", {"DBInstances": [{}]}, "create-db-instance"),
    ("describe-instances", {"Reservations": [{"Instances": [{"Tags": p.tags("host")}]}]},
     "run-instances"),
])
def test_resource_appearing_after_preflight(interrupted, sandbox, monkeypatch, op, existing, blocked):
    recovery = p.preflight(TARGET, recover=True)
    original = p.aws
    monkeypatch.setattr(p, "aws", lambda service, action, **kw:
                        existing if action == op else original(service, action, **kw))
    with pytest.raises(RuntimeError, match="exists"):
        p.apply(TARGET, recovery)
    assert not any(action == blocked and not args.get("DryRun") for _, action, args in sandbox)


def test_invalid_recovery_token_and_boundary(interrupted):
    saved = p.LEDGER.read_text()
    header, events = saved.split("\n", 1)
    p.LEDGER.write_text(json.dumps({**json.loads(header), "launch_token": "broken"})+"\n"+events)
    with pytest.raises(ValueError):
        p.main()
    p.LEDGER.write_text(saved + '{"ready":true}\n')
    with pytest.raises(RuntimeError, match="boundary"):
        p.main()


def test_sanitized_service_diagnostic(monkeypatch):
    message = "Missing necessary credentials. Please check UsingWithRDS.IAM.ServiceLinkedRoles.html"
    error = ("An error occurred (InvalidParameterValue) when calling the CreateDBSubnetGroup "
             "operation: " + message + " arn:aws:iam::000000000000:user/example token=private\ntrace")
    monkeypatch.setattr(p.subprocess, "run", lambda *a, **kw:
                        p.subprocess.CompletedProcess([], 1, stderr=error))
    with pytest.raises(RuntimeError) as caught:
        p.aws("rds", "describe-db-subnet-groups")
    text = str(caught.value)
    assert message in text and "InvalidParameterValue" in text
    assert not any(value in text for value in ("arn:", "private", "trace", "example"))
    assert p.diagnostic("unknown sensitive text")[1] == "No service message available"


def test_recovery_rejects_original_confirmation(interrupted, sandbox, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["provision.py", "--recover", "--confirm", p.CONFIRM])
    with pytest.raises(RuntimeError, match="acknowledgement"):
        p.main()
    assert not sandbox


def test_existing_token_blocks_untagged_instance(interrupted, monkeypatch):
    token = json.loads(p.LEDGER.read_text().splitlines()[0])["launch_token"]
    original = p.aws

    def duplicate(service, op, **args):
        if op == "describe-instances":
            return {"Reservations": [{"Instances": [{"ClientToken": token}]}]}
        return original(service, op, **args)

    monkeypatch.setattr(p, "aws", duplicate)
    with pytest.raises(RuntimeError, match="instance exists"):
        p.main()


def test_recovery_failure_keeps_both_ledgers(interrupted, monkeypatch):
    original = p.aws
    saved = p.LEDGER.read_bytes()

    def interrupted_create(service, op, **args):
        if op == "create-log-group":
            raise RuntimeError("timeout")
        return original(service, op, **args)

    monkeypatch.setattr(p, "aws", interrupted_create)
    monkeypatch.setattr(sys, "argv", ["provision.py", "--recover", "--confirm", p.RECOVER])
    with pytest.raises(RuntimeError, match="timeout"):
        p.main()
    assert p.LEDGER.read_bytes() == saved
    assert json.loads(p.recovery_ledger().read_text().splitlines()[-1]) == {"request": "create-log-group"}
    with pytest.raises(RuntimeError, match="already attempted"):
        p.main()
