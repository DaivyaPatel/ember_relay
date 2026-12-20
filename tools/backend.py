"""Build the staff API archive and an opt-in update of the smoke stack."""

import hashlib
import json
import re
from copy import deepcopy
from pathlib import Path
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from ember_cloud.runtime import ROUTES

from tools.smoke_stack import package


def archive(root: Path, wheels: Path) -> Path:
    files: dict[str, bytes] = {}
    for src in ("apps/cloud/src", "packages/protocol/src"):
        base = root / src
        for item in base.glob("ember_*/*.py"):
            files[item.relative_to(base).as_posix()] = item.read_bytes()
    for name in ("index.html", "shift.js"):
        files["staff/" + name] = (root / "apps/web/dist/staff" / name).read_bytes()
    lock = (root / "requirements/core.lock").read_text()
    for lib in ("cryptography", "cffi", "pycparser"):
        line = next(s for s in lock.splitlines() if s.startswith(lib + "=="))
        version = line.split()[0].split("==")[1]
        (wheel,) = wheels.glob(f"{lib}-{version}-*.whl")
        if lib != "pycparser" and not wheel.name.endswith("x86_64.whl"):
            raise ValueError("Use Linux x86_64 Lambda wheels")
        digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
        if "--hash=sha256:" + digest not in line:
            raise ValueError("Untrusted wheel")
        with ZipFile(wheel) as z:
            for entry in z.namelist():
                if not entry.endswith("/"):
                    files[entry] = z.read(entry)
    target = root / "dist/backend.zip"
    target.parent.mkdir(exist_ok=True)
    with ZipFile(target, "w") as out:
        for name, data in sorted(files.items()):
            info = ZipInfo(name)
            info.external_attr = 0o100644 << 16
            out.writestr(info, data, compress_type=ZIP_DEFLATED)
    return target


def template(base: dict[str, Any], digest: str) -> dict[str, Any]:
    if not re.fullmatch("[a-f0-9]{64}", digest):
        raise ValueError("Expected artifact SHA-256")
    doc = deepcopy(base)
    doc["Parameters"] = {
        "ArtifactBucket": {
            "Type": "String",
            "AllowedPattern": "[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]",
        }
    }
    r = doc["Resources"]
    r["StaffApi"] = {
        "Type": "AWS::Serverless::HttpApi",
        "Properties": {
            "StageName": "$default",
            "Tags": {"Project": "ember-relay"},
            "DefaultRouteSettings": {
                "ThrottlingBurstLimit": 40,
                "ThrottlingRateLimit": 10,
            },
        },
    }
    origin = {
        "Fn::Sub": "https://${StaffApi}.execute-api.${AWS::Region}.${AWS::URLSuffix}"
    }
    doc["Outputs"]["StaffOrigin"] = {"Value": origin}
    r["StaffRole"] = deepcopy(r["SmokeRole"])
    r["StaffRole"]["Properties"]["Policies"] = []
    for mode, routes in ROUTES.items():
        logs = mode + "Logs"
        r[logs] = deepcopy(r["SmokeLogs"])
        role = mode + "Role"
        policies = r[role]["Properties"]["Policies"]
        log = deepcopy(r["SmokeRole"]["Properties"]["Policies"][0])
        log["PolicyDocument"]["Statement"][0]["Resource"]["Fn::GetAtt"][0] = logs
        policies.append(log)
        env: dict[str, Any] = {"EMBER_MODE": mode}
        if mode != "Staff":
            env.update(
                EMBER_TABLE={"Ref": "Ledger"},
                EMBER_KEY={"Fn::GetAtt": ["PassKey", "Arn"]},
            )
            statements = policies[0]["PolicyDocument"]["Statement"]
            statements[0]["Action"] = ["dynamodb:GetItem"]

            def scoped(actions: list[str], prefixes: list[str]) -> dict[str, Any]:
                return {
                    "Effect": "Allow",
                    "Action": ["dynamodb:" + a for a in actions],
                    "Resource": {"Fn::GetAtt": ["Ledger", "Arn"]},
                    "Condition": {
                        "ForAllValues:StringLike": {"dynamodb:LeadingKeys": prefixes},
                        "Null": {"dynamodb:LeadingKeys": "false"},
                    },
                }

            if mode == "Signer":
                statements.extend(
                    [
                        scoped(["PutItem"], ["ACTOR#*", "SHIFT#DEMO7#*"]),
                        scoped(["ConditionCheckItem"], ["SITE#DEMO7"]),
                        scoped(["UpdateItem"], ["SHIFT#DEMO7#*"]),
                    ]
                )
            if mode == "Receipt":
                statements.extend(
                    [
                        scoped(["DeleteItem"], ["SESSION#*"]),
                        scoped(["ConditionCheckItem"], ["SHIFT#DEMO7#*"]),
                        scoped(["UpdateItem"], ["SITE#DEMO7", "SHIFT#DEMO7#*"]),
                    ]
                )
        events = {}
        for route in routes:
            method, path = route.split()
            name = path.strip("/").title().replace("-", "").replace(".", "") or "Home"
            events[name] = {
                "Type": "HttpApi",
                "Properties": {
                    "ApiId": {"Ref": "StaffApi"},
                    "Path": path,
                    "Method": method,
                    "PayloadFormatVersion": "2.0",
                },
            }
        r[mode + "Handler"] = {
            "Type": "AWS::Serverless::Function",
            "Properties": {
                "CodeUri": {
                    "Bucket": {"Ref": "ArtifactBucket"},
                    "Key": f"ember-relay/{digest}.zip",
                },
                "Handler": "ember_cloud.runtime.handler",
                "Runtime": "python3.13",
                "MemorySize": 256,
                "Timeout": 9,
                "Role": {"Fn::GetAtt": [role, "Arn"]},
                "LoggingConfig": {"LogGroup": {"Ref": logs}},
                "Environment": {"Variables": env},
                "Events": events,
            },
        }
    return doc


if __name__ == "__main__":
    import sys

    root = Path.cwd()
    base = json.loads(package(root).read_text())
    path = archive(root, Path(sys.argv[1]))
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    target = path.with_name("backend.json")
    target.write_text(
        json.dumps(template(base, digest), indent=2) + "\n", encoding="utf8"
    )
    print(f"{target} uses ember-relay/{digest}.zip")
