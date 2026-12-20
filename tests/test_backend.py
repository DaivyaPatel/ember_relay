import json
from pathlib import Path

import pytest
from ember_cloud.runtime import ROUTES, handler

from tools.backend import template


def test_stack_boundary() -> None:
    base = json.loads(Path("infra/template.json").read_text())
    doc = template(base, "a" * 64)
    resources = doc["Resources"]
    for name in ("Ledger", "PassKey", "Smoke", "Gateway", "SmokeRole"):
        assert resources[name] == base["Resources"][name]
    for mode, routes in ROUTES.items():
        props = resources[mode + "Handler"]["Properties"]
        assert props["Role"]["Fn::GetAtt"][0] == mode + "Role"
        assert props["Environment"]["Variables"]["EMBER_MODE"] == mode
        policy = json.dumps(resources[mode + "Role"])
        assert ("kms:Sign" in policy) == (mode == "Signer")
        assert ("dynamodb:PutItem" in policy) == (mode == "Signer")
        assert ("dynamodb:DeleteItem" in policy) == (mode == "Receipt")
        assert ("dynamodb:GetItem" in policy) == (mode != "Staff")
        assert resources[mode + "Logs"]["Properties"]["RetentionInDays"] == 7
        events = [e["Properties"] for e in props["Events"].values()]
        assert {e["Method"] + " " + e["Path"] for e in events} == set(routes)
        assert all(e["ApiId"] == {"Ref": "StaffApi"} for e in events)


def test_fail_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EMBER_MODE", "Signer")
    monkeypatch.setenv("AWS_REGION", "ap-south-1")
    request = {
        "apiId": "example123",
        "domainName": "example123.execute-api.ap-south-1.amazonaws.com",
    }
    for headers in (
        {},
        {"origin": "https://other.example", "authorization": "Bearer " + "A" * 43},
        {
            "origin": "https://" + request["domainName"],
            "authorization": "Bearer invalid",
        },
    ):
        assert (
            handler(
                {
                    "requestContext": request,
                    "headers": headers,
                    "routeKey": "POST /claims",
                },
                None,
            )["statusCode"]
            == 403
        )
