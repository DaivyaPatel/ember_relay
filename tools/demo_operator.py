"""Private console for a single synthetic shift. Never deploy this as a route."""

import argparse
import base64
import hashlib
import json
import secrets
import sys
import time
import urllib.request
from importlib import import_module
from typing import Any

# The local build inserts only public shift material and stack identifiers.
CONFIG: dict[str, str] = {}
KEY = {"pk": "SITE#DEMO7", "sk": "ACTIVE"}


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def validate(config: dict[str, str], public: bytes) -> dict[str, str]:
    raw = config["manifest"]
    m = json.loads(raw)
    desk = base64.b64decode(config["desk"], validate=True)
    if (
        m["site"] != "DEMO7"
        or digest(raw.encode()) != config["digest"]
        or digest(public) != m["cloud_fingerprint"]
        or digest(desk) != m["desk_fingerprint"]
    ):
        raise ValueError("Public keys or manifest do not match")
    return dict(
        KEY,
        digest=config["digest"],
        approvedDeskDigest=config["digest"],
        deskId="desk1",
        deskKey=m["desk_fingerprint"],
        manifest=raw,
        cloudPublic=base64.b64encode(public).decode(),
        deskPublic=config["desk"],
        shiftId=m["shift"],
    )


def check(table: Any, expected: dict[str, str], register: bool = False) -> str:
    row = table.get_item(Key=KEY, ConsistentRead=True).get("Item")
    if not row and register:
        table.put_item(
            Item=dict(expected, phase="WAITING"),
            ConditionExpression="attribute_not_exists(pk)",
        )
        row = table.get_item(Key=KEY, ConsistentRead=True).get("Item")
    if not row or any(row.get(k) != v for k, v in expected.items()):
        raise ValueError("Missing or different shift. Stop without replacing it.")
    if row["phase"] not in ("OPEN", "WAITING"):
        raise ValueError("Inactive shift")
    return str(row["phase"])


def issue(table: Any, expected: dict[str, str], role: str, team: str) -> str:
    if role not in ("dispatch", "control", "relay", "desk", "delivery") or team not in (
        "A",
        "B",
    ):
        raise ValueError("Unknown demo role")
    token = secrets.token_urlsafe(32)
    actor = "desk1" if role in ("desk", "delivery") else role + team
    table.put_item(
        Item=dict(
            pk="SESSION#" + digest(token.encode()),
            sk="GRANT",
            actor=actor,
            team=team,
            actorRole=role,
            digest=expected["digest"],
            expires=int(time.time()) + (60 if role == "desk" else 900),
        ),
        ConditionExpression="attribute_not_exists(pk)",
    )
    return token


def ready(table: Any, expected: dict[str, str], origin: str) -> None:
    token = issue(table, expected, "desk", "A")
    request = urllib.request.Request(
        origin + "/ready",
        data=json.dumps({"digest": expected["digest"]}).encode(),
        headers={
            "Origin": origin,
            "Content-Type": "application/json",
            "Authorization": "Bearer " + token,
        },
    )
    with urllib.request.urlopen(request, timeout=14) as result:
        if result.status != 200 or json.load(result) != "ready":
            raise ValueError("Desk acknowledgement failed")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["check", "register", "sessions", "ready"])
    args = parser.parse_args()
    if not CONFIG or not sys.stdin.isatty() or not sys.stdout.isatty():
        raise ValueError("Use the configured copy in a private interactive terminal")
    aws = import_module("boto3").Session(region_name="ap-south-1")
    if aws.client("sts").get_caller_identity()["Account"] != CONFIG["account"]:
        raise ValueError("Wrong AWS account")
    key = aws.client("kms").get_public_key(KeyId=CONFIG["key"])
    if key["KeyUsage"] != "SIGN_VERIFY" or key["KeySpec"] != "ECC_NIST_P256":
        raise ValueError("Wrong signing key")
    expected = validate(CONFIG, key["PublicKey"])
    table = aws.resource("dynamodb").Table(CONFIG["table"])
    print(
        "DEMO7", expected["shiftId"], check(table, expected, args.action == "register")
    )
    if args.action == "sessions":
        if (
            input("Private screen, synthetic staff only. Type ISSUE to continue: ")
            != "ISSUE"
        ):
            return
        for role, team in (
            ("control", "A"),
            ("dispatch", "A"),
            ("dispatch", "B"),
            ("relay", "A"),
            ("relay", "B"),
            ("delivery", "A"),
        ):
            print(role, team, issue(table, expected, role, team))
        print("Private demo sessions expire in 15 minutes.")
    if args.action == "ready":
        if (
            input("Confirm the matching Pi desk is online and staffed. Type READY: ")
            != "READY"
        ):
            return
        ready(table, expected, CONFIG["origin"])
        print("Desk acknowledged. Request a place within five minutes.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(
            "Stopped",
            type(exc).__name__,
            getattr(exc, "response", {}).get("Error", {}).get("Code", ""),
            getattr(exc, "code", ""),
        )
        sys.exit(1)
