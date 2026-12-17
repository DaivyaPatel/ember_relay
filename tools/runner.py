"""Run trusted development commands with isolated scratch space and bounded logs."""

import os
import subprocess
from collections.abc import Collection, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import IO


@dataclass(frozen=True)
class Output:
    text: str
    truncated: bool


@dataclass(frozen=True)
class Result:
    returncode: int
    stdout: Output
    stderr: Output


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

    masks = {value.encode() for value in secrets if value}
    env = {key.upper() if os.name == "nt" else key: os.environ[key] for key in inherit}
    if os.name == "nt":
        env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
    with TemporaryDirectory(dir=cwd, prefix=".run-") as scratch:
        env.update(TEMP=scratch, TMP=scratch, TMPDIR=scratch)
        with subprocess.Popen(
            list(argv),
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        ) as child:
            assert child.stdout is not None and child.stderr is not None
            with ThreadPoolExecutor(max_workers=2) as pool:
                out = pool.submit(_capture, child.stdout, limit, masks)
                err = pool.submit(_capture, child.stderr, limit, masks)
                return Result(child.wait(), out.result(), err.result())
