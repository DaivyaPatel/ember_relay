"""Run the E1 checks on Python 3.13."""

import subprocess
import sys
from tempfile import TemporaryDirectory


def main() -> None:
    for command in (
        ["ruff", "check", "relay", "tools", "tests"],
        ["ruff", "format", "--check", "relay", "tools", "tests"],
        ["mypy", "relay", "tools", "tests"],
    ):
        subprocess.run([sys.executable, "-m", *command], check=True)
    with TemporaryDirectory(dir=".") as tmp:
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-p",
                "no:cacheprovider",
                "-q",
                "--basetemp",
                tmp + "/tests",
            ],
            check=True,
        )


if __name__ == "__main__":
    main()
