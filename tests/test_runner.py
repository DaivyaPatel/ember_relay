import json
import os
import sys
from pathlib import Path

import pytest

from tools.runner import Output, run

PYTHON = [sys.executable, "-I", "-X", "utf8", "-c"]


def test_process_context(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cwd = tmp_path / "desk दिल्ली"
    cwd.mkdir()
    marker = cwd / "keep"
    marker.write_bytes(b"unchanged")
    monkeypatch.setenv("STAFF", "desk")
    monkeypatch.setenv("PRIVATE_TOKEN", "private")
    before = dict(os.environ)
    original = Path.cwd()
    program = """
import json, os, sys, tempfile
from pathlib import Path
scratch = Path(tempfile.gettempdir())
(scratch / "scratch.txt").write_text("test")
print(json.dumps([os.getcwd(), sys.argv[1:], os.getenv("STAFF"),
                  os.getenv("PRIVATE_TOKEN"), sys.stdin.read(), str(scratch)]))
"""
    args = ["two words", "सर्दी", "", "x & echo hidden", 'a"b']
    paths = set()
    for _ in range(2):
        result = run([*PYTHON, program, *args], cwd=cwd, inherit=["STAFF"])
        assert result.returncode == 0, result.stderr
        *context, scratch = json.loads(result.stdout.text)
        assert context == [str(cwd), args, "desk", None, ""]
        assert Path(scratch).parent == cwd
        paths.add(scratch)
    assert len(paths) == 2
    assert list(cwd.iterdir()) == [marker]
    assert marker.read_bytes() == b"unchanged"
    assert dict(os.environ) == before
    assert Path.cwd() == original


def test_drain_both_pipes_and_preserve_exit(tmp_path: Path) -> None:
    program = """
import sys
sys.stderr.write("x" * 2000000)
sys.stdout.write("y" * 2000000)
sys.exit(17)
"""
    result = run([*PYTHON, program], cwd=tmp_path, limit=32)
    assert result.returncode == 17
    assert result.stdout == Output("y" * 32, True)
    assert result.stderr == Output("x" * 32, True)


def test_mask_overlaps_and_cutoff(tmp_path: Path) -> None:
    program = "import sys; sys.stdout.write('xxsecret'); sys.stderr.write('ababa')"
    result = run([*PYTHON, program], cwd=tmp_path, secrets=["secret", "aba"], limit=5)
    assert result.stdout == Output("xx***", True)
    assert result.stderr == Output("*****", False)


def test_zero_capture(tmp_path: Path) -> None:
    result = run([*PYTHON, "print(42)"], cwd=tmp_path, limit=0)
    assert result.stdout == Output("", True)
    assert result.stderr == Output("", False)


def test_invalid_invocation(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        run("echo hello", cwd=tmp_path)
    with pytest.raises(ValueError):
        run(["python"], cwd=tmp_path)
    with pytest.raises(ValueError):
        run(PYTHON, cwd=Path("."))
    with pytest.raises(ValueError):
        run(PYTHON, cwd=tmp_path, limit=-1)
    with pytest.raises(FileNotFoundError):
        run([str(tmp_path / "absent.exe")], cwd=tmp_path)
    assert not list(tmp_path.iterdir())
