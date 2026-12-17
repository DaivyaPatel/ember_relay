"""Own a Windows job or a POSIX process group until the command ends."""

import os
import signal
import subprocess
import sys
import time
from collections.abc import Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, suppress
from pathlib import Path

if sys.platform == "win32":
    import ctypes
    from ctypes.wintypes import BOOL, DWORD, HANDLE

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
    kernel.CreateJobObjectW.restype = HANDLE
    kernel.OpenProcess.argtypes = [DWORD, BOOL, DWORD]
    kernel.OpenProcess.restype = HANDLE
    kernel.AssignProcessToJobObject.argtypes = [HANDLE, HANDLE]
    kernel.TerminateJobObject.argtypes = [HANDLE, DWORD]
    kernel.QueryInformationJobObject.argtypes = [
        HANDLE,
        DWORD,
        ctypes.c_void_p,
        DWORD,
        ctypes.c_void_p,
    ]
    kernel.CloseHandle.argtypes = [HANDLE]
    kernel.WaitForSingleObject.argtypes = [HANDLE, DWORD]

    # Don't start the requested program until the launcher belongs to our job.
    _LAUNCH = """
import subprocess, sys
if sys.stdin.buffer.read(1) == b'1':
    sys.exit(subprocess.call(sys.argv[1:], stdin=subprocess.DEVNULL))
"""

    class _Accounting(ctypes.Structure):
        _fields_ = (
            ("times", ctypes.c_longlong * 4),
            ("page_faults", DWORD),
            ("total", DWORD),
            ("active", DWORD),
            ("terminated", DWORD),
        )

    def _members(job: int) -> list[int]:
        # JobObjectBasicProcessIdList has two DWORDs followed by ULONG_PTRs.
        capacity = 16
        while True:
            ids = (ctypes.c_size_t * capacity)()
            buffer = ctypes.create_string_buffer(8 + ctypes.sizeof(ids))
            if kernel.QueryInformationJobObject(
                job, 3, buffer, ctypes.sizeof(buffer), None
            ):
                count = DWORD.from_buffer(buffer, 4).value
                return list(type(ids).from_buffer(buffer, 8)[:count])
            error = ctypes.get_last_error()
            if error != 234:  # ERROR_MORE_DATA
                raise ctypes.WinError(error)
            capacity *= 2

    def _stop_job(job: int) -> None:
        handles: list[int] = []
        try:
            try:
                for pid in _members(job):
                    handle = kernel.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
                    if handle:
                        handles.append(handle)
            finally:
                deadline = time.monotonic() + 5
                _terminate(job, deadline)
            for handle in handles:
                remaining = max(0, int((deadline - time.monotonic()) * 1000))
                if kernel.WaitForSingleObject(handle, remaining) != 0:
                    raise TimeoutError("Windows process did not finish exiting")
        finally:
            for handle in handles:
                kernel.CloseHandle(handle)

    def _terminate(job: int, deadline: float) -> None:
        if not kernel.TerminateJobObject(job, 1):
            raise ctypes.WinError(ctypes.get_last_error())
        # Job termination can return before the last descendant releases its handles.
        accounting = _Accounting()
        while True:
            if not kernel.QueryInformationJobObject(
                job, 1, ctypes.byref(accounting), ctypes.sizeof(accounting), None
            ):
                raise ctypes.WinError(ctypes.get_last_error())
            if accounting.active == 0:
                return
            if time.monotonic() >= deadline:
                raise TimeoutError("Windows job still has active processes")
            time.sleep(0.01)

    def _attach(job: int, pid: int) -> None:
        process_set_quota = 0x0100
        process_terminate = 0x0001
        handle = kernel.OpenProcess(process_set_quota | process_terminate, False, pid)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            if not kernel.AssignProcessToJobObject(job, handle):
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            kernel.CloseHandle(handle)


@contextmanager
def owned_process(
    argv: Sequence[str], cwd: Path, env: dict[str, str]
) -> Iterator[tuple[subprocess.Popen[bytes], ThreadPoolExecutor]]:
    windows = sys.platform == "win32"
    command = list(argv)
    if sys.platform == "win32":
        if not Path(argv[0]).is_file():
            raise FileNotFoundError(argv[0])
        command = [sys.executable, "-I", "-S", "-c", _LAUNCH, *argv]
    with (
        subprocess.Popen(
            command,
            cwd=cwd,
            env=env,
            start_new_session=not windows,
            stdin=subprocess.PIPE if windows else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        ) as child,
        ThreadPoolExecutor(max_workers=2) as pool,
    ):
        if sys.platform == "win32":
            job = kernel.CreateJobObjectW(None, None)
            if not job:
                raise ctypes.WinError(ctypes.get_last_error())
            try:
                _attach(job, child.pid)
                assert child.stdin is not None
                child.stdin.write(b"1")
                child.stdin.close()
                yield child, pool
            finally:
                try:
                    _stop_job(job)
                finally:
                    kernel.CloseHandle(job)
        else:
            try:
                yield child, pool
            finally:
                with suppress(ProcessLookupError):
                    os.killpg(child.pid, signal.SIGKILL)
