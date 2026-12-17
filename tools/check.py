"""Run the offline checks in the same order locally and in CI."""

import os
import shutil
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path

from tools.runner import run

ROOT = Path(__file__).resolve().parents[1]


def commands() -> list[list[str]]:
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if npm is None:
        raise FileNotFoundError("Install Node and npm before running checks")
    python = sys.executable
    return [
        [python, "-m", "ruff", "check", "."],
        [python, "-m", "ruff", "format", "--check", "."],
        [python, "-m", "mypy", "apps", "packages", "tests", "tools"],
        [python, "-m", "pytest", "-q", "tests"],
        [npm, "run", "lint"],
        [npm, "run", "format:check"],
        [npm, "run", "typecheck"],
        [npm, "test"],
    ]


def execute(steps: Iterable[Sequence[str]], cwd: Path) -> int:
    allowed = ("PATH", "PATHEXT", "COMSPEC", "LANG", "SYSTEMDRIVE", "WINDIR")
    inherit = [key for key in allowed if key in os.environ]
    for step in steps:
        print(">", Path(step[0]).name, *step[1:], flush=True)
        result = run(step, cwd=cwd, inherit=inherit, timeout=180)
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


if __name__ == "__main__":
    sys.exit(execute(commands(), ROOT))
