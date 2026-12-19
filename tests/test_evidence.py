import pytest

from tools.evidence import Timing, difference, stats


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
