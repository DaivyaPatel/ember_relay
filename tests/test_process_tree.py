import os
import sys
import threading
from pathlib import Path

import pytest

from tools.runner import run

PYTHON = [sys.executable, "-I", "-c"]
HOLDER = """
import os, time
from pathlib import Path
with open('held', 'w') as stream:
    print('holding', flush=True)
    Path('ready').write_text(str(os.getpid()))
    time.sleep(20)
"""
PARENT = f"""
import os, subprocess, sys, time
from pathlib import Path
Path('parent').write_text(str(os.getpid()))
child = subprocess.Popen([sys.executable, '-I', '-c', {HOLDER!r}])
while not Path('ready').exists():
    time.sleep(0.01)
"""


def alive(pid: int) -> bool:
    if sys.platform == "win32":
        import ctypes
        from ctypes.wintypes import HANDLE

        kernel = ctypes.WinDLL("kernel32")
        kernel.OpenProcess.restype = HANDLE
        handle = kernel.OpenProcess(0x00100000, False, pid)
        if not handle:
            return False
        try:
            return bool(kernel.WaitForSingleObject(HANDLE(handle), 0) == 258)
        finally:
            kernel.CloseHandle(HANDLE(handle))
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    stat = Path(f"/proc/{pid}/stat")
    try:
        return not stat.read_text().split(") ")[1].startswith("Z")
    except FileNotFoundError:
        return False


@pytest.mark.parametrize("reason", ["timeout", "cancelled", "exited"])
def test_cleanup_and_reuse(tmp_path: Path, reason: str) -> None:
    cancel = threading.Event()
    timer = threading.Timer(2, cancel.set)
    if reason == "cancelled":
        timer.start()
    program = PARENT if reason == "exited" else PARENT + "child.wait()"
    try:
        result = run(
            [*PYTHON, program],
            cwd=tmp_path,
            timeout=2 if reason == "timeout" else 8,
            cancel=cancel,
        )
    finally:
        timer.cancel()
    assert result.reason == reason
    assert 0 < result.elapsed < 10
    assert result.stdout.text.strip() == "holding"
    for marker in ("ready", "parent"):
        pid = int((tmp_path / marker).read_text())
        assert not alive(pid)
    check = "from pathlib import Path; Path('held').rename('released')"
    second = run([*PYTHON, check], cwd=tmp_path)
    assert second.reason == "exited" and second.returncode == 0
    assert (tmp_path / "released").exists()
    assert not list(tmp_path.glob(".run-*"))


def test_cancel_before_start(tmp_path: Path) -> None:
    event = threading.Event()
    event.set()
    result = run([*PYTHON, "open('unexpected','w')"], cwd=tmp_path, cancel=event)
    assert result.reason == "cancelled" and result.elapsed == 0
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("timeout", [0, -1, float("inf"), float("nan")])
def test_invalid_timeout(tmp_path: Path, timeout: float) -> None:
    with pytest.raises(ValueError):
        run(PYTHON, cwd=tmp_path, timeout=timeout)
