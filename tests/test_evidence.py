from typing import Any

import pytest

from tools.evidence import Timing, difference, schedules, stats
from tools.optics import summarize


def test_matched_arithmetic() -> None:
    desk = Timing(31, 124, 120)
    phone = Timing(31, 43, 120)
    assert desk.delay == 93 and phone.delay == 12
    assert difference(desk, phone) == 81 and difference(phone, desk) == -81
    assert phone.early and not desk.early
    assert not Timing(31, 120, 120).early
    for invalid in (
        Timing(None, 43, 120),
        Timing(31, None, 120),
        Timing(31, 181, 120),
        Timing(31, 43, 120, True),
        Timing(31, 43, None),
    ):
        assert difference(desk, invalid) is None
    with pytest.raises(ValueError):
        Timing(31, 30, 120)
    with pytest.raises(ValueError):
        Timing(31, float("nan"), 120)


def test_rank() -> None:
    assert stats([]) is None
    assert stats(list(range(1, 21))) == (10.5, 19)
    assert stats([1, 3, 2]) == (2, 3)
    with pytest.raises(ValueError):
        stats([-1])


def test_all_interleavings() -> None:
    counts = schedules()
    assert len(counts) == 6
    assert sorted(counts.values()) == [1, 1, 2, 2, 2, 2]
    assert all(
        count == 2 for key, count in counts.items() if key.split()[1].startswith("read")
    )


def test_scan_sheet() -> None:
    samples: list[dict[str, Any]] = [
        dict(
            source="physical",
            direction=d,
            condition=c,
            index=i,
            attempts=1,
            outcome="success",
            ms=i,
        )
        for d in ("P1", "A1")
        for c in ("bright", "dim")
        for i in range(1, 11)
    ]
    samples[0].update(attempts=2, outcome="timeout", ms=5000)
    samples[1].update(outcome="failed", ms=5000)
    samples[2].update(attempts=2)
    assert "7/10 | 2 | 1 | 1 | 8 | 6.50 | 10.00" in summarize(samples, "physical")
    for bad in (
        samples[:-1],
        [*samples, samples[0]],
        [dict(samples[0], source="generated"), *samples[1:]],
    ):
        with pytest.raises(ValueError):
            summarize(bad, "physical")
