"""Run a synchronized group of local workers against a disposable trial."""

import math
import multiprocessing
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from enum import IntEnum
from threading import Barrier, BrokenBarrierError
from time import monotonic
from typing import Protocol


class Outcome(IntEnum):
    SUCCESS = 1
    CONFLICT = 2
    DUPLICATE = 3
    ERROR = 4
    ABORTED = 5
    TIMEOUT = 6


@dataclass(frozen=True)
class Report[Rows]:
    outcomes: tuple[Outcome, ...]
    rows: Rows
    elapsed: float
    deadline_reached: bool
    exitcode: int

    @property
    def failed(self) -> bool:
        return (
            self.deadline_reached
            or self.exitcode != 0
            or any(
                value in (Outcome.ERROR, Outcome.ABORTED, Outcome.TIMEOUT)
                for value in self.outcomes
            )
        )


class _Slots(Protocol):
    def __setitem__(self, index: int, value: int, /) -> None: ...


def _compete(
    count: int,
    slots: _Slots,
    prepare: Callable[[int], None] | None,
    operation: Callable[[int], Outcome],
) -> None:
    gate = Barrier(count)

    def worker(index: int) -> None:
        try:
            if prepare is not None:
                prepare(index)
        except Exception as error:
            slots[index] = (
                Outcome.TIMEOUT if isinstance(error, TimeoutError) else Outcome.ERROR
            )
            gate.abort()
            return
        try:
            gate.wait()
        except BrokenBarrierError:
            slots[index] = Outcome.ABORTED
            return
        try:
            result = operation(index)
            slots[index] = result if isinstance(result, Outcome) else Outcome.ERROR
        except TimeoutError:
            slots[index] = Outcome.TIMEOUT
        except Exception:
            slots[index] = Outcome.ERROR

    with ThreadPoolExecutor(max_workers=count) as pool:
        list(pool.map(worker, range(count)))


def race[Rows](
    count: int,
    operation: Callable[[int], Outcome],
    snapshot: Callable[[], Rows],
    *,
    prepare: Callable[[int], None] | None = None,
    timeout: float = 15,
) -> Report[Rows]:
    """Bound the worker phase, then read authoritative state in the caller."""
    if count < 1 or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("Expected workers and a finite positive timeout")
    context = multiprocessing.get_context("spawn")
    # One writer per byte. Killing a stalled worker cannot strand a queue lock.
    slots = context.RawArray("B", count)
    process = context.Process(target=_compete, args=(count, slots, prepare, operation))
    start = monotonic()
    process.start()
    try:
        process.join(max(0, timeout - (monotonic() - start)))
        expired = process.is_alive()
    finally:
        if process.is_alive():
            process.kill()
            process.join(5)
        if process.is_alive():
            raise TimeoutError("Workers are still running. Snapshot refused.")
        exitcode = process.exitcode
        process.close()
    if exitcode is None:
        raise RuntimeError("Worker process has no exit status")
    missing = Outcome.TIMEOUT if expired else Outcome.ERROR
    outcomes = tuple(Outcome(code) if code else missing for code in slots)
    return Report(outcomes, snapshot(), monotonic() - start, expired, exitcode)
