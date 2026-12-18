"""Read-only account checks for the single-region demo."""

import argparse
import json
import math
import os
import re
import shutil
from collections.abc import Callable, Sequence
from pathlib import Path

from tools.runner import run

ROOT = Path(__file__).resolve().parents[1]
REGION = "ap-south-1"
STACK = "basera-relay"
STACK_ACTIONS = (
    "cloudformation:CreateChangeSet",
    "cloudformation:DescribeChangeSet",
    "cloudformation:ExecuteChangeSet",
    "cloudformation:DescribeStacks",
    "cloudformation:DeleteStack",
)
Query = Callable[..., dict[str, object]]


class Blocked(Exception):
    """A prerequisite could not be verified."""


def query(region: str, service: str, operation: str, *args: str) -> dict[str, object]:
    executable = shutil.which("aws")
    if not executable:
        raise Blocked("AWS CLI missing")
    allowed = (
        "HOME",
        "USERPROFILE",
        "PATH",
        "AWS_PROFILE",
        "AWS_CONFIG_FILE",
        "AWS_LOGIN_CACHE_DIRECTORY",
        "AWS_SHARED_CREDENTIALS_FILE",
        "AWS_ACCESS_KEY_ID",
        "AWS_SECRET_ACCESS_KEY",
        "AWS_SESSION_TOKEN",
    )
    try:
        result = run(
            [
                executable,
                service,
                operation,
                *args,
                "--region",
                region,
                "--output",
                "json",
                "--no-cli-pager",
                "--no-cli-auto-prompt",
            ],
            cwd=ROOT,
            inherit=[key for key in allowed if key in os.environ],
            timeout=20,
        )
    except OSError:
        raise Blocked("Could not start AWS CLI") from None
    if result.reason != "exited" or result.returncode or result.stdout.truncated:
        raise Blocked(
            f"{service} {operation} failed. Check session, network and permissions."
        )
    try:
        data = json.loads(result.stdout.text)
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise Blocked(f"Invalid {service} response")
    return data


def simulate(
    call: Query, principal: str, resource: str, actions: tuple[str, ...]
) -> None:
    response = call(
        "us-east-1",
        "iam",
        "simulate-principal-policy",
        "--policy-source-arn",
        principal,
        "--action-names",
        *actions,
        "--resource-arns",
        resource,
    )
    rows = response.get("EvaluationResults")
    if (
        not isinstance(rows, list)
        or response.get("IsTruncated")
        or response.get("NextToken")
    ):
        raise Blocked("Incomplete IAM simulation")
    pending = set(actions)
    for row in rows:
        if not isinstance(row, dict):
            raise Blocked("Invalid IAM result")
        name = row.get("EvalActionName")
        if (
            not isinstance(name, str)
            or name not in pending
            or row.get("EvalResourceName") != resource
        ):
            raise Blocked("Unexpected IAM result")
        if row.get("EvalDecision") != "allowed" or row.get("MissingContextValues"):
            raise Blocked(f"Permission unconfirmed for {name}")
        pending.remove(name)
    if pending:
        raise Blocked("Missing IAM decisions")


def check_account(principal: str, call: Query) -> tuple[str, str]:
    match = re.fullmatch(
        r"arn:aws:iam::([0-9]{12}):(user|role)/([\w+=,.@/-]+)", principal, re.ASCII
    )
    if not match:
        raise Blocked("Supply the intended IAM user or role ARN")
    account, kind, path = match.groups()
    identity = call(REGION, "sts", "get-caller-identity")
    arn = identity.get("Arn")
    expected = (
        principal
        if kind == "user"
        else f"arn:aws:sts::{account}:assumed-role/{path.split('/')[-1]}"
    )
    if (
        identity.get("Account") != account
        or not isinstance(arn, str)
        or (arn if kind == "user" else arn.rpartition("/")[0]) != expected
    ):
        raise Blocked("Unexpected caller or account")
    plan = call("us-east-1", "freetier", "get-account-plan-state")
    kind_of_plan = plan.get("accountPlanType")
    credits = plan.get("accountPlanRemainingCredits")
    if (
        plan.get("accountId") != account
        or plan.get("accountPlanStatus") != "ACTIVE"
        or kind_of_plan not in ("FREE", "PAID")
    ):
        raise Blocked("Active account plan unconfirmed")
    if not isinstance(credits, dict) or credits.get("unit") != "USD":
        raise Blocked("USD credit balance unavailable")
    amount = credits.get("amount")
    if (
        isinstance(amount, bool)
        or not isinstance(amount, int | float)
        or not 0 < amount < math.inf
    ):
        raise Blocked("Positive credit balance unconfirmed")
    return account, f"{kind_of_plan} plan active, reported credits USD {amount}."


def check(principal: str, call: Query = query) -> str:
    account, summary = check_account(principal, call)
    stack = f"arn:aws:cloudformation:{REGION}:{account}:stack/{STACK}/*"
    simulate(call, principal, stack, STACK_ACTIONS)
    simulate(call, principal, "*", ("kms:CreateKey",))
    return f"{summary} Baseline simulation passed."


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--live", action="store_true", help="Allow read-only AWS queries"
    )
    parser.add_argument("--principal", help="Expected deployment IAM user or role ARN")
    parser.add_argument(
        "--account-only", action="store_true", help="Check identity and plan only"
    )
    parser.add_argument("--owner", help="Teardown owner")
    args = parser.parse_args(argv)
    print(f"Target {REGION} / {STACK}. No deployment.")
    missing = [name for name in ("aws", "sam") if not shutil.which(name)]
    if missing:
        print("Missing CLI tools:", ", ".join(missing))
    if not args.live:
        print("Offline only. Account and permissions unverified.")
        return 1
    if args.account_only:
        if "aws" in missing or not args.principal:
            print("Account checks require AWS CLI and --principal.")
            return 1
        try:
            _, summary = check_account(args.principal, query)
        except Blocked as error:
            print("Blocked:", error)
            return 1
        print(summary, "Deployment permissions unverified.")
        return 0
    if missing or not args.principal or not (args.owner or "").strip():
        print("Live checks require both tools, --principal and --owner.")
        return 1
    try:
        print(check(args.principal))
    except Blocked as error:
        print("Blocked:", error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
