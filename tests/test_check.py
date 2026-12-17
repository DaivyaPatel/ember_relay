import sys
from pathlib import Path

import pytest

from tools.check import execute


def test_first_failure_stops_checks(tmp_path: Path) -> None:
    steps = [
        [sys.executable, "-c", "pass"],
        [sys.executable, "-c", "raise SystemExit(37)"],
        [sys.executable, "-c", "open('unexpected', 'w')"],
    ]
    assert execute(steps, tmp_path) == 37
    assert not list(tmp_path.iterdir())


def test_no_ambient_credentials(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "synthetic-secret")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "synthetic-secret")
    code = "import os; print(os.getenv('GITHUB_TOKEN'), os.getenv('AWS_SECRET_ACCESS_KEY'))"
    assert execute([[sys.executable, "-c", code]], tmp_path) == 0
    log = capsys.readouterr().out
    assert "None None" in log
    assert "synthetic-secret" not in log
