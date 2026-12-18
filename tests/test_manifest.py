import json
import re
from dataclasses import FrozenInstanceError, replace

import pytest
from basera_protocol import ApprovedShift, Manifest, Position

RESCUE = Position("R1", "cloud", "P1")
WALK_IN = Position("W1", "desk", "P2")
SHIFT = Manifest("DEMO7", "012345abcdef", "a" * 64, "b" * 64, (RESCUE, WALK_IN))


def test_new_shift_uses_fresh_nonce() -> None:
    def create() -> Manifest:
        return Manifest.new(
            cloud_fingerprint="a" * 64,
            desk_fingerprint="b" * 64,
            rescue_id="P1",
            walk_in_id="P2",
        )

    first, second = create(), create()
    assert re.fullmatch("[0-9a-f]{12}", first.shift)
    assert first.shift != second.shift
    assert first.digest != second.digest


def test_independent_views_converge_and_freeze() -> None:
    view = json.loads(SHIFT.canonical_bytes())
    view["positions"].reverse()
    desk = Manifest.from_json(
        json.dumps(dict(reversed(view.items())), indent=2).encode()
    )
    assert desk == SHIFT
    assert (
        desk.digest
        == "16dd474a52e125678343a8ef91fce41b2b21eab0b41aa7b4374974da3e087f36"
    )
    active = ApprovedShift(
        manifest=desk, cloud_digest=SHIFT.digest, desk_digest=desk.digest
    )
    with pytest.raises(FrozenInstanceError):
        active.manifest = SHIFT  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        active.manifest.positions[0].physical_id = "P3"  # type: ignore[misc]
    assert active.manifest.digest == SHIFT.digest


@pytest.mark.parametrize(
    "field", ["site", "shift", "cloud_fingerprint", "desk_fingerprint", "positions"]
)
def test_missing_fields(field: str) -> None:
    view = json.loads(SHIFT.canonical_bytes())
    del view[field]
    with pytest.raises(ValueError):
        Manifest.from_json(json.dumps(view).encode())


@pytest.mark.parametrize(
    "field,value",
    [
        ("site", "OTHER"),
        ("shift", "ABCDEF012345"),
        ("shift", 123456789012),
        ("desk_fingerprint", "a" * 64),
        ("cloud_fingerprint", "abc"),
        ("unexpected", True),
        ("positions", []),
        ("positions", [None, False]),
    ],
)
def test_invalid_fields(field: str, value: object) -> None:
    view = json.loads(SHIFT.canonical_bytes())
    view[field] = value
    with pytest.raises(ValueError):
        Manifest.from_json(json.dumps(view).encode())


@pytest.mark.parametrize(
    "change",
    [
        {"owner": "desk"},
        {"physical_id": "P2"},
        {"physical_id": "p2"},
        {"physical_id": ""},
        {"slot": "W1", "owner": "desk"},
        {"slot": "R2"},
    ],
)
def test_wrong_owner_or_position(change: dict[str, str]) -> None:
    view = json.loads(SHIFT.canonical_bytes())
    view["positions"][0].update(change)
    with pytest.raises(ValueError):
        Manifest.from_json(json.dumps(view).encode())


@pytest.mark.parametrize(
    "payload",
    [
        b'{"site":"DEMO7",' + SHIFT.canonical_bytes()[1:],
        SHIFT.canonical_bytes().replace(b'"slot":"R1"', b'"slot":"W1","slot":"R1"'),
        SHIFT.canonical_bytes().replace(b'"owner":"desk",', b""),
        b"[" * 4097,
        b"\xff",
        b"null",
    ],
)
def test_ambiguous_or_malformed_json(payload: bytes) -> None:
    with pytest.raises(ValueError):
        Manifest.from_json(payload)


@pytest.mark.parametrize(
    "changed",
    [
        replace(SHIFT, shift="112345abcdef"),
        replace(SHIFT, cloud_fingerprint="c" * 64),
        replace(SHIFT, desk_fingerprint="d" * 64),
        replace(SHIFT, positions=(RESCUE, Position("W1", "desk", "P3"))),
    ],
)
def test_old_approvals_cannot_open_changed_manifest(changed: Manifest) -> None:
    assert changed.digest != SHIFT.digest
    for cloud, desk in [
        (SHIFT.digest, changed.digest),
        (changed.digest, SHIFT.digest),
        (SHIFT.digest, SHIFT.digest),
        ("", changed.digest),
    ]:
        with pytest.raises(ValueError, match="approvals"):
            ApprovedShift(manifest=changed, cloud_digest=cloud, desk_digest=desk)
