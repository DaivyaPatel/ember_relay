import shutil

import pytest

from tools import aws_check as aws
from tools.runner import Output, Result

ACCOUNT = "123456789012"
ROLE = f"arn:aws:iam::{ACCOUNT}:role/team/deployer"
SESSION = f"arn:aws:sts::{ACCOUNT}:assumed-role/deployer/test"
USER = f"arn:aws:iam::{ACCOUNT}:user/test"


class FakeAWS:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.identity: dict[str, object] = {"Account": ACCOUNT, "Arn": SESSION}
        self.plan: dict[str, object] = {
            "accountId": ACCOUNT,
            "accountPlanType": "FREE",
            "accountPlanStatus": "ACTIVE",
            "accountPlanRemainingCredits": {"unit": "USD", "amount": 12.5},
        }
        self.decision: dict[str, object] = {}
        self.omit = False

    def __call__(
        self, region: str, service: str, operation: str, *args: str
    ) -> dict[str, object]:
        self.calls.append(operation)
        if service == "sts":
            assert region == "ap-south-1"
            return self.identity
        assert region == "us-east-1"
        if service == "freetier":
            return self.plan
        assert service == "iam" and operation == "simulate-principal-policy"
        assert args[0] == "--policy-source-arn" and args[1] in (ROLE, USER)
        actions = args[3:-2]
        assert actions in (aws.STACK_ACTIONS, ("kms:CreateKey",))
        assert args[-1] == (
            "*"
            if actions == ("kms:CreateKey",)
            else f"arn:aws:cloudformation:ap-south-1:{ACCOUNT}:stack/basera-relay/*"
        )
        return {
            "EvaluationResults": [
                {
                    "EvalActionName": action,
                    "EvalDecision": "allowed",
                    "EvalResourceName": args[-1],
                    **self.decision,
                }
                for action in actions
                if not self.omit
            ]
        }


@pytest.mark.parametrize(("principal", "caller"), [(ROLE, SESSION), (USER, USER)])
def test_baseline(principal: str, caller: str) -> None:
    api = FakeAWS()
    api.identity["Arn"] = caller
    assert "12.5" in aws.check(principal, api)
    assert api.calls == [
        "get-caller-identity",
        "get-account-plan-state",
        "simulate-principal-policy",
        "simulate-principal-policy",
    ]


@pytest.mark.parametrize(
    "caller", [USER, SESSION.replace("deployer", "deployer2"), "root"]
)
def test_wrong_identity(caller: str) -> None:
    api = FakeAWS()
    api.identity["Arn"] = caller
    with pytest.raises(aws.Blocked):
        aws.check(ROLE, api)
    assert len(api.calls) == 1


@pytest.mark.parametrize(
    "change",
    [
        {"accountId": "000000000000"},
        {"accountPlanStatus": "EXPIRED"},
        {"accountPlanType": "unknown"},
        {"accountPlanRemainingCredits": None},
        *[
            {"accountPlanRemainingCredits": {"amount": value, "unit": "USD"}}
            for value in [0, True, "5", float("nan"), float("inf")]
        ],
    ],
)
def test_invalid_plan(change: dict[str, object]) -> None:
    api = FakeAWS()
    api.plan.update(change)
    with pytest.raises(aws.Blocked):
        aws.check(ROLE, api)
    assert len(api.calls) == 2


@pytest.mark.parametrize(
    "decision",
    [
        {"EvalDecision": "explicitDeny"},
        {"EvalDecision": "implicitDeny"},
        {"MissingContextValues": ["aws:RequestedRegion"]},
        {"EvalResourceName": "*"},
        {"EvalActionName": "other"},
        {},
    ],
)
def test_stop_at_first_unverified_permission(decision: dict[str, object]) -> None:
    api = FakeAWS()
    api.decision = decision
    api.omit = not decision
    with pytest.raises(aws.Blocked):
        aws.check(ROLE, api)
    assert len(api.calls) == 3


def test_account_only(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    api = FakeAWS()
    monkeypatch.setattr(aws, "query", api)
    monkeypatch.setattr(shutil, "which", lambda name: name if name == "aws" else None)
    args = ["--account-only", "--principal", ROLE]
    assert aws.main(args) == 1
    assert aws.main(["--live", "--account-only"]) == 1
    assert api.calls == []
    assert aws.main(["--live", *args]) == 0
    assert api.calls == ["get-caller-identity", "get-account-plan-state"]
    output = capsys.readouterr().out
    assert "FREE plan active" in output
    assert "Deployment permissions unverified" in output
    assert ACCOUNT not in output
    api.identity["Arn"] = f"arn:aws:iam::{ACCOUNT}:root"
    assert aws.main(["--live", *args]) == 1
    assert api.calls[-1] == "get-caller-identity"


def test_explicit_live_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: name)
    monkeypatch.setattr(aws, "check", lambda _: pytest.fail("unexpected AWS call"))
    assert aws.main([]) == 1
    assert aws.main(["--principal", ROLE, "--owner", "operator"]) == 1
    assert aws.main(["--live", "--principal", ROLE, "--owner", " "]) == 1
    monkeypatch.setattr(shutil, "which", lambda _: None)
    assert aws.main(["--live", "--principal", ROLE, "--owner", "operator"]) == 1


@pytest.mark.parametrize(
    "result",
    [
        Result(1, Output("", False), Output("private", False), "exited", 0),
        Result(0, Output("{}", True), Output("", False), "exited", 0),
        Result(0, Output("{}", False), Output("", False), "timeout", 20),
        Result(0, Output("private", False), Output("", False), "exited", 0),
    ],
)
def test_cli_failure(monkeypatch: pytest.MonkeyPatch, result: Result) -> None:
    monkeypatch.setattr(shutil, "which", lambda _: "aws")
    monkeypatch.setattr(aws, "run", lambda *a, **kw: result)
    with pytest.raises(aws.Blocked) as exc:
        aws.query(aws.REGION, "sts", "get-caller-identity")
    assert "private" not in str(exc.value)
