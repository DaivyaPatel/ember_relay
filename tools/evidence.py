"""Summarize one common-clock outage trial without imputing missing events."""

import argparse
import json
from collections.abc import Sequence
from dataclasses import dataclass
from math import ceil, isfinite
from pathlib import Path
from statistics import median

DESK = "Synthetic desk-only"
PHONE = "Synthetic phone relay"


@dataclass(frozen=True)
class Timing:
    start: float | None
    finish: float | None
    reconnect: float | None
    deviation: bool = False

    def __post_init__(self) -> None:
        if any(
            v is not None and (not isfinite(v) or v < 0)
            for v in (self.start, self.finish, self.reconnect)
        ):
            raise ValueError("Invalid common stopwatch reading")
        if (
            self.start is not None
            and self.finish is not None
            and self.finish < self.start
        ):
            raise ValueError("Investigate confirmation before admission")

    @property
    def delay(self) -> float | None:
        if self.start is None or self.finish is None or self.finish > 180:
            return None
        return self.finish - self.start

    @property
    def early(self) -> bool:
        return (
            self.delay is not None
            and self.finish is not None
            and self.reconnect is not None
            and self.finish < self.reconnect
        )


def difference(desk: Timing, phone: Timing) -> float | None:
    if (
        any(r.deviation or r.reconnect is None for r in (desk, phone))
        or desk.delay is None
        or phone.delay is None
    ):
        return None
    return desk.delay - phone.delay


def stats(samples: Sequence[float]) -> tuple[float, float] | None:
    if not samples:
        return None
    if any(not isfinite(s) or s < 0 for s in samples):
        raise ValueError("Invalid duration")
    return median(samples), sorted(samples)[ceil(0.95 * len(samples)) - 1]


def fmt(v: float | None) -> str:
    return "unknown" if v is None else f"{v:.3f}"


def report(source: Path) -> str:
    rows = json.loads(source.read_text(encoding="utf8"))
    if len(rows) != 11:
        raise ValueError(
            "Retain all eleven scheduled rows, including missing observations"
        )
    groups: dict[int, dict[str, Timing]] = {}
    details = [
        "| Run | Pair | Path | Cut | S | F | R | Desk ack | Attempts at seconds | Outcome |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for i, row in enumerate(rows):
        pair = i // 2 + 1 if i < 10 else None
        condition = (
            "Both links down" if pair is None else DESK if i % 4 in (0, 3) else PHONE
        )
        if (row["id"], row["pair"], row["condition"]) != (i + 1, pair, condition):
            raise ValueError("Check trial order")
        final = row["final"]
        if final and (
            final["visits"] != 1 or (row["F"] is not None and not final["arrival"])
        ):
            raise ValueError("Investigate ledger or display mismatch")
        notes = list(row["deviations"])
        if not final:
            notes.append("missing audit")
        if row["S"] is None:
            notes.append("local commit unverified")
        if row["F"] is None or row["F"] > 180:
            notes.append("display unresolved")
        if row["R"] is None:
            notes.append("reconnect unknown")
        if row["phone"] != (pair is not None):
            notes.append("phone path deviation")
        if final and (final["pending"] or not final["synced"]):
            notes.append("pending reconciliation")
        t = Timing(row["S"], row["F"], row["R"], bool(notes))
        if pair:
            groups.setdefault(pair, {})[condition] = t
        attempts = ", ".join(f"{k} {v:.3f}" for k, v in row["attempts"])
        details.append(
            f"| {i + 1} | {pair or 'separate'} | {condition} | {fmt(row.get('start'))} | {fmt(t.start)} | {fmt(t.finish)} | {fmt(t.reconnect)} | {fmt(row['restored'])} | {attempts or 'none'} | {', '.join(notes) or 'reconciled'} |"
        )
    summary = [
        "| Pair | Synthetic desk-only delay | Synthetic phone relay delay | Seconds saved |",
        "|---|---|---|---|",
    ]
    usable = []
    for n, g in groups.items():
        d, p = g[DESK], g[PHONE]
        diff = difference(d, p)
        if diff is not None:
            usable.append(diff)
        summary.append(f"| {n} | {fmt(d.delay)} | {fmt(p.delay)} | {fmt(diff)} |")
    for name in (DESK, PHONE):
        summary.append(
            f"\n{name} confirmed before reconnection in {sum(g[name].early for g in groups.values())}/5 runs."
        )
    summary.append(
        f"\nMedian reduction in this simulation was {fmt(median(usable) if usable else None)} seconds across {len(usable)}/5 usable pairs."
    )
    return "\n".join([*summary, "", *details]) + "\n"


def schedules() -> dict[str, int]:
    """Each actor reads once, then writes only on its cached positive read."""
    from itertools import permutations

    outcomes = {}
    for order in permutations(("read-A", "write-A", "read-B", "write-B")):
        if any(
            order.index("read-" + actor) > order.index("write-" + actor)
            for actor in "AB"
        ):
            continue
        promises: list[str] = []
        cached = {}
        for step in order:
            operation, actor = step.split("-")
            if operation == "read":
                cached[actor] = not promises
            elif cached[actor]:
                promises.append(actor)
        outcomes[" ".join(order)] = len(promises)
    return outcomes


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    print(report(parser.parse_args().source), end="")
