"""Run trusted development commands with isolated scratch space and bounded logs."""

import math
import os
import subprocess
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic
from typing import IO, Literal

from tools.process_tree import owned_process

Reason = Literal["exited", "timeout", "cancelled"]


@dataclass(frozen=True)
class Output:
    text: str
    truncated: bool


@dataclass(frozen=True)
class Result:
    returncode: int
    stdout: Output
    stderr: Output
    reason: Reason
    elapsed: float


def _wait(
    child: subprocess.Popen[bytes], deadline: float, cancel: Event | None
) -> Reason:
    while child.poll() is None:
        if cancel is not None and cancel.is_set():
            return "cancelled"
        remaining = deadline - monotonic()
        if remaining <= 0:
            return "timeout"
        try:
            child.wait(timeout=min(remaining, 0.05))
        except subprocess.TimeoutExpired:
            continue
    return "exited"


def _capture(stream: IO[bytes], limit: int, secrets: set[bytes]) -> Output:
    # Look past the cutoff so a secret straddling it cannot leak a prefix.
    window = limit + max(map(len, secrets), default=1)
    data = bytearray()
    with stream:
        while chunk := stream.read(65536):
            if len(data) < window:
                data.extend(chunk[: window - len(data)])

    visible = data[:limit]
    for secret in secrets:
        start = data.find(secret)
        while 0 <= start < limit:
            end = min(start + len(secret), limit)
            visible[start:end] = b"*" * (end - start)
            start = data.find(secret, start + 1)
    return Output(visible.decode("utf-8", errors="replace"), len(data) > limit)


def run(
    argv: Sequence[str],
    *,
    cwd: Path,
    inherit: Collection[str] = (),
    secrets: Collection[str] = (),
    limit: int = 65536,
    timeout: float = 60,
    cancel: Event | None = None,
) -> Result:
    """Pass named environment values only. Supply exact UTF-8 secrets to mask."""
    if isinstance(argv, str | bytes) or not argv or not Path(argv[0]).is_absolute():
        raise ValueError("Provide an argument list with an absolute executable path")
    if not cwd.is_absolute() or not cwd.is_dir():
        raise ValueError("Expected an absolute working directory")
    if limit < 0 or isinstance(inherit, str) or isinstance(secrets, str):
        raise ValueError(
            "Expected a nonnegative limit and collections of names or values"
        )

    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("Expected a finite positive timeout")
    if cancel is not None and cancel.is_set():
        return Result(-1, Output("", False), Output("", False), "cancelled", 0)
    started = monotonic()
    masks = {value.encode() for value in secrets if value}
    env = {key.upper() if os.name == "nt" else key: os.environ[key] for key in inherit}
    if os.name == "nt":
        env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
    with TemporaryDirectory(dir=cwd, prefix=".run-") as scratch:
        env.update(TEMP=scratch, TMP=scratch, TMPDIR=scratch)
        with owned_process(argv, cwd, env) as (child, pool):
            assert child.stdout is not None and child.stderr is not None
            out = pool.submit(_capture, child.stdout, limit, masks)
            err = pool.submit(_capture, child.stderr, limit, masks)
            reason = _wait(child, started + timeout, cancel)
    return Result(
        child.wait(), out.result(), err.result(), reason, monotonic() - started
    )
