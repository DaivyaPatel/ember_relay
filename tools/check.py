"""Run the offline checks in the same order locally and in CI."""

import os
import shutil
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.runner import run

ROOT = Path(__file__).resolve().parents[1]


def commands() -> list[list[str]]:
    node = shutil.which("node")
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if npm is None or node is None:
        raise FileNotFoundError("Install Node and npm before running checks")
    python = sys.executable
    return [
        [python, "-m", "ruff", "check", "."],
        [python, "-m", "ruff", "format", "--check", "."],
        [python, "-m", "mypy", "apps", "packages", "tests", "tools", "relay"],
        [python, "-m", "pytest", "-p", "no:cacheprovider", "-q", "tests"],
        [npm, "run", "lint"],
        [npm, "run", "format:check"],
        [npm, "run", "typecheck"],
        [npm, "test"],
        [node, "tests/vectors/verify.mjs"],
    ]


def execute(
    steps: Iterable[Sequence[str]], cwd: Path, *, secrets: Sequence[str] = ()
) -> int:
    allowed = ("PATH", "PATHEXT", "COMSPEC", "LANG", "SYSTEMDRIVE", "WINDIR")
    inherit = [key for key in allowed if key in os.environ]
    for index, step in enumerate(steps, 1):
        print(f"Check {index} ({Path(step[0]).name})", flush=True)
        result = run(step, cwd=cwd, inherit=inherit, timeout=180, secrets=secrets)
        for output in (result.stdout, result.stderr):
            if output.text:
                print(output.text, end="")
            if output.truncated:
                print("[output truncated]")
        if result.reason != "exited":
            print(f"Check ended with {result.reason} after {result.elapsed:.1f}s")
            return 124
        if result.returncode:
            return result.returncode
    return 0


def check_wheels() -> int:
    # Stale build output must not mask a missing module.
    with TemporaryDirectory(dir=ROOT, prefix=".run-") as directory:
        staging = Path(directory)
        projects = ["packages/protocol", "apps/cloud", "apps/desk"]
        for project in projects:
            shutil.copytree(
                ROOT / project / "src",
                staging / project / "src",
                ignore=shutil.ignore_patterns("*.egg-info", "__pycache__", ".env*"),
            )
            shutil.copyfile(
                ROOT / project / "pyproject.toml", staging / project / "pyproject.toml"
            )
        smoke = [sys.executable, "-I", "-S", str(ROOT / "tests/check_wheel.py")]
        return execute(
            [
                [
                    sys.executable,
                    "-m",
                    "pip",
                    "wheel",
                    "--no-cache-dir",
                    "--no-index",
                    "--no-build-isolation",
                    "--no-deps",
                    "-w",
                    "dist",
                    *projects,
                ],
                [*smoke, "cloud"],
                [*smoke, "desk"],
            ],
            staging,
        )


if __name__ == "__main__":
    sys.exit(execute(commands(), ROOT) or check_wheels())
