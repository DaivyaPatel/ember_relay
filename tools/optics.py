"""Summarize generated QR or independently observed physical scans."""

import argparse
import json
from math import isfinite
from pathlib import Path
from typing import Any

from tools.evidence import stats


def summarize(rows: list[dict[str, Any]], source: str) -> str:
    if source not in ("generated", "physical"):
        raise ValueError("Unknown source")
    conditions = ("high", "reduced") if source == "generated" else ("bright", "dim")
    lines = [
        "| Direction | Condition | First / total | Extra attempts | Failures | Timeouts | Successful n | Median ms | p95 ms |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    expected = {
        (d, c, i) for d in ("P1", "A1") for c in conditions for i in range(1, 11)
    }
    for r in rows:
        key = (r["direction"], r["condition"], r["index"])
        if (
            key not in expected
            or type(r["index"]) is not int
            or r["source"] != source
            or type(r["attempts"]) is not int
            or r["attempts"] < 1
            or r["outcome"] not in ("failed", "timeout", "success")
            or type(r["ms"]) not in (float, int)
            or not isfinite(r["ms"])
            or r["ms"] < 0
        ):
            raise ValueError("Invalid, mixed or repeated observation")
        expected.remove(key)
    if expected:
        raise ValueError("Missing scheduled observations")
    for d in ("P1", "A1"):
        for c in (*conditions, "all"):
            subset = [
                r for r in rows if r["direction"] == d and c in ("all", r["condition"])
            ]
            good = [r for r in subset if r["outcome"] == "success"]
            times = stats([r["ms"] for r in good])
            first = sum(r["attempts"] == 1 for r in good)
            retries = sum(r["attempts"] - 1 for r in subset)
            failures = sum(r["outcome"] == "failed" for r in subset)
            timeouts = sum(r["outcome"] == "timeout" for r in subset)
            timing = (
                "unknown | unknown" if not times else f"{times[0]:.2f} | {times[1]:.2f}"
            )
            lines.append(
                f"| {d} | {c} | {first}/{len(subset)} | {retries} | {failures} | {timeouts} | {len(good)} | {timing} |"
            )
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", choices=["generated", "physical"])
    parser.add_argument("file", type=Path)
    args = parser.parse_args()
    print(summarize(json.loads(args.file.read_text(encoding="utf8")), args.source))
