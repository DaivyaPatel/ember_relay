"""Check local development prerequisites and explicitly requested integrations."""

import argparse
import json
import os
import shutil
import sqlite3
import sys
from collections.abc import Sequence
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from tools.runner import run

ROOT = Path(__file__).resolve().parents[1]
CAMERA_PYTHON = (
    ROOT
    / ".runtime/camera"
    / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
)


@dataclass(frozen=True)
class Finding:
    name: str
    status: Literal["ready", "missing", "inaccessible", "untested", "mismatch"]
    action: str = ""


def storage(directory: Path) -> Finding:
    if not directory.exists():
        return Finding("SQLite", "missing", "Create the requested storage directory.")
    try:
        with TemporaryDirectory(dir=directory, prefix=".run-") as folder:
            path = Path(folder) / "probe.db"
            with closing(sqlite3.connect(path)) as db:
                db.execute("CREATE TABLE probe (value INTEGER)")
                db.execute("INSERT INTO probe VALUES (1)")
                db.commit()
            with closing(sqlite3.connect(path)) as db:
                if db.execute("SELECT value FROM probe").fetchone() != (1,):
                    raise sqlite3.DatabaseError
    except (OSError, sqlite3.Error):
        return Finding(
            "SQLite", "inaccessible", "Check directory permissions and free space."
        )
    return Finding("SQLite", "ready")


def probe(
    name: str,
    program: str,
    args: list[str],
    action: str,
    *,
    version: str | None = None,
    aws: bool = False,
) -> Finding:
    executable = shutil.which(program)
    if not executable:
        status: Literal["missing", "inaccessible"] = (
            "inaccessible" if Path(program).exists() else "missing"
        )
        return Finding(name, status, action)
    allowed = ["PATH", "PATHEXT", "COMSPEC", "SYSTEMDRIVE", "WINDIR", "LANG"]
    if aws:
        allowed.extend(
            [
                "HOME",
                "USERPROFILE",
                "AWS_PROFILE",
                "AWS_REGION",
                "AWS_DEFAULT_REGION",
                "AWS_ACCESS_KEY_ID",
                "AWS_SECRET_ACCESS_KEY",
                "AWS_SESSION_TOKEN",
                "AWS_CONFIG_FILE",
                "AWS_SHARED_CREDENTIALS_FILE",
            ]
        )
    try:
        result = run(
            [executable, *args],
            cwd=ROOT,
            timeout=12,
            limit=2048,
            inherit=[key for key in allowed if key in os.environ],
        )
    except OSError:
        return Finding(name, "inaccessible", action)
    if result.reason != "exited":
        return Finding(name, "inaccessible", "Probe timed out. " + action)
    if result.returncode:
        if not aws and "ModuleNotFoundError" in result.stderr.text:
            return Finding(name, "missing", action)
        if aws and "expired" in result.stderr.text.lower():
            action = "Refresh the expired AWS session and retry."
        return Finding(name, "inaccessible", action)
    if version and result.stdout.text.strip() != version:
        return Finding(name, "mismatch", f"Install {name} {version}.")
    return Finding(name, "ready")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--storage", type=Path, default=ROOT, help="Existing SQLite directory"
    )
    parser.add_argument(
        "--camera", action="store_true", help="Open and release camera 0"
    )
    parser.add_argument(
        "--pi", metavar="HOST", help="Test TCP connectivity to SSH port 22"
    )
    parser.add_argument("--aws", action="store_true", help="Check SAM and call AWS STS")
    args = parser.parse_args(argv)
    python = (ROOT / ".python-version").read_text().strip()
    engines = json.loads((ROOT / "package.json").read_text())["engines"]
    core = [
        Finding("Python", "ready")
        if python == ".".join(map(str, sys.version_info[:3]))
        else Finding("Python", "mismatch", f"Activate Python {python}."),
        storage(args.storage),
        probe(
            "Node",
            "node",
            ["--version"],
            "Install Node from .nvmrc.",
            version="v" + engines["node"],
        ),
        probe(
            "npm",
            "npm.cmd" if os.name == "nt" else "npm",
            ["--version"],
            "Install npm from package.json.",
            version=engines["npm"],
        ),
    ]
    optional = [
        probe(
            "ZBar",
            str(CAMERA_PYTHON),
            ["-I", "-c", "from pyzbar.pyzbar import decode"],
            "Install the camera environment and native ZBar library.",
        ),
        probe(
            "Camera",
            str(CAMERA_PYTHON),
            [
                "-I",
                "-c",
                "import cv2,sys; c=cv2.VideoCapture(0); ok=c.isOpened(); c.release(); sys.exit(not ok)",
            ],
            "Check OpenCV, camera permissions and whether another app owns device 0.",
        )
        if args.camera
        else Finding("Camera", "untested", "Use --camera on the camera host."),
        probe(
            "Pi SSH port",
            sys.executable,
            [
                "-I",
                "-c",
                "import socket,sys; socket.create_connection((sys.argv[1],22),4).close()",
                args.pi,
            ],
            "Check the Pi hostname, LAN and SSH service.",
        )
        if args.pi
        else Finding("Pi SSH port", "untested", "Use --pi HOST on the private LAN."),
        probe("SAM", "sam", ["--version"], "Install or repair the SAM CLI.")
        if args.aws
        else Finding("SAM", "untested", "Use --aws to check cloud tooling."),
        probe(
            "AWS STS",
            "aws",
            [
                "sts",
                "get-caller-identity",
                "--query",
                "Account != null",
                "--output",
                "text",
            ],
            "Check the AWS CLI, active profile and network.",
            aws=True,
        )
        if args.aws
        else Finding("AWS STS", "untested", "Use --aws to check credentials."),
    ]
    for finding in core + optional:
        print(f"{finding.name:<12} {finding.status:<13} {finding.action}".rstrip())
    return int(any(finding.status != "ready" for finding in core))


if __name__ == "__main__":
    sys.exit(main())
