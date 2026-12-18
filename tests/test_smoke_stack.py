import json
import shutil
from pathlib import Path

import pytest

from infra.smoke import index
from infra.smoke.index import health
from tools.smoke_stack import ROOT, package

TEMPLATE = json.loads((ROOT / "infra/template.json").read_text(encoding="utf-8"))
RESOURCES = TEMPLATE["Resources"]


def test_operational_limits() -> None:
    assert RESOURCES["Ledger"]["Properties"]["OnDemandThroughput"] == {
        "MaxWriteRequestUnits": 10
    }
    assert RESOURCES["Gateway"]["Properties"]["DefaultRouteSettings"] == {
        "ThrottlingBurstLimit": 5,
        "ThrottlingRateLimit": 2,
    }


def test_safe_failure_logs(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    event = {
        "body": "raw-body",
        "headers": {"authorization": "signature", "x-amz-security-token": "session"},
        "key": "private-key",
    }
    assert health(event, None)["statusCode"] == 404
    event["routeKey"] = "GET /health"
    assert health(event, None)["statusCode"] == 200

    def fail(request: object) -> dict[str, object]:
        raise RuntimeError(str(request))

    monkeypatch.setattr(index, "_probe", fail)
    assert health(event, None) == {"statusCode": 500, "body": "Internal error"}
    captured = capsys.readouterr()
    assert captured.err == ""
    assert [json.loads(line) for line in captured.out.splitlines()] == [
        {"category": "unknown_route", "status": 404},
        {"category": "internal_error", "status": 500},
    ]


def test_deployment_tags_for_generated_resource_ids() -> None:
    assert RESOURCES["Gateway"]["Properties"]["Tags"] == {"Project": "ember-relay"}
    assert RESOURCES["PassKey"]["Properties"]["Tags"] == [
        {"Key": "Project", "Value": "ember-relay"}
    ]


def test_only_health_route_requires_iam() -> None:
    api = RESOURCES["Gateway"]["Properties"]
    assert api["Auth"] == {"EnableIamAuthorizer": True, "DefaultAuthorizer": "AWS_IAM"}
    functions = {
        key
        for key, value in RESOURCES.items()
        if value["Type"] == "AWS::Serverless::Function"
    }
    assert functions == {"Smoke"}
    smoke = RESOURCES["Smoke"]["Properties"]
    assert smoke["Role"] == {"Fn::GetAtt": ["SmokeRole", "Arn"]}
    assert smoke["Events"] == {
        "Probe": {
            "Type": "HttpApi",
            "Properties": {
                "ApiId": {"Ref": "Gateway"},
                "Path": "/health",
                "Method": "GET",
            },
        }
    }
    assert smoke["LoggingConfig"]["LogGroup"] == {"Ref": "SmokeLogs"}
    assert RESOURCES["SmokeLogs"]["Properties"]["RetentionInDays"] == 7
    assert TEMPLATE["Outputs"]["HealthInvokeArn"]["Value"]["Fn::Sub"].endswith(
        "/demo/GET/health"
    )
    assert health({"routeKey": "GET /health"}, None) == {
        "statusCode": 200,
        "body": "ember-relay:ok",
    }


@pytest.mark.parametrize(
    "event", [None, {}, {"routeKey": "POST /health"}, {"routeKey": "GET /claims"}]
)
def test_no_other_route(event: object) -> None:
    assert health(event, None)["statusCode"] == 404


def test_exact_role_grants() -> None:
    expected = {
        "SmokeRole": {"SmokeLogs": ["logs:CreateLogStream", "logs:PutLogEvents"]},
        "SignerRole": {
            "Ledger": ["dynamodb:GetItem", "dynamodb:UpdateItem"],
            "PassKey": ["kms:Sign"],
        },
        "ReceiptRole": {"Ledger": ["dynamodb:GetItem", "dynamodb:UpdateItem"]},
        "ReaderRole": {"Ledger": ["dynamodb:GetItem", "dynamodb:Query"]},
    }
    roles = {
        key
        for key, value in RESOURCES.items()
        if value["Type"].startswith("AWS::IAM::")
    }
    assert roles == expected.keys()
    for name, grants in expected.items():
        role = RESOURCES[name]["Properties"]
        assert set(role) == {"AssumeRolePolicyDocument", "Policies"}
        assert role["AssumeRolePolicyDocument"]["Statement"] == [
            {
                "Action": "sts:AssumeRole",
                "Effect": "Allow",
                "Principal": {"Service": "lambda.amazonaws.com"},
            }
        ]
        (policy,) = role["Policies"]
        statements = policy["PolicyDocument"]["Statement"]
        assert len(statements) == len(grants)
        for grant, (resource, actions) in zip(statements, grants.items(), strict=True):
            assert grant["Effect"] == "Allow"
            assert grant["Resource"] == {"Fn::GetAtt": [resource, "Arn"]}
            assert grant["Action"] == actions
            if resource == "PassKey":
                assert grant["Condition"] == {
                    "StringEquals": {"kms:SigningAlgorithm": "ECDSA_SHA_256"}
                }
    key = RESOURCES["PassKey"]["Properties"]
    assert (key["KeySpec"], key["KeyUsage"], key["PendingWindowInDays"]) == (
        "ECC_NIST_P256",
        "SIGN_VERIFY",
        7,
    )
    assert RESOURCES["Ledger"]["Properties"]["BillingMode"] == "PAY_PER_REQUEST"


def test_console_package_matches_build(tmp_path: Path) -> None:
    build = tmp_path / ".aws-sam/build/Smoke"
    build.mkdir(parents=True)
    shutil.copytree(ROOT / "infra", tmp_path / "infra")
    with pytest.raises(FileNotFoundError):
        package(tmp_path)
    artifact = build / "index.py"
    artifact.write_text("stale", encoding="utf-8")
    with pytest.raises(ValueError, match="Rebuild"):
        package(tmp_path)
    shutil.copyfile(ROOT / "infra/smoke/index.py", artifact)
    document = json.loads(package(tmp_path).read_text(encoding="utf-8"))
    smoke = document["Resources"]["Smoke"]["Properties"]
    assert smoke.pop("InlineCode") == artifact.read_text(encoding="utf-8")
    assert "CodeUri" not in smoke
    smoke["CodeUri"] = "smoke/"
    assert document == TEMPLATE
