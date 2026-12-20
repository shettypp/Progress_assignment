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
            return {"AssociationId": "association"}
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
