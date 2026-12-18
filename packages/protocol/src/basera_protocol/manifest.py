"""Immutable inventory and key bindings shared by dispatch and the desk."""

import hashlib
import json
import re
import secrets
from dataclasses import asdict, dataclass


def _require(value: object, pattern: str, field: str) -> None:
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise ValueError(f"Invalid {field}")


def _unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate manifest field")
    return fields


@dataclass(frozen=True, slots=True)
class Position:
    slot: str
    owner: str
    physical_id: str

    def __post_init__(self) -> None:
        _require(self.slot, "R1|W1", "slot")
        _require(self.owner, "cloud" if self.slot == "R1" else "desk", "slot owner")
        _require(self.physical_id, "[A-Z0-9][A-Z0-9_-]{0,31}", "physical position")


@dataclass(frozen=True, slots=True)
class Manifest:
    site: str
    shift: str
    cloud_fingerprint: str
    desk_fingerprint: str
    positions: tuple[Position, Position]

    def __post_init__(self) -> None:
        _require(self.site, "DEMO7", "site")
        _require(self.shift, "[0-9a-f]{12}", "shift")
        for key in (self.cloud_fingerprint, self.desk_fingerprint):
            _require(key, "[0-9a-f]{64}", "key fingerprint")
        if self.cloud_fingerprint == self.desk_fingerprint:
            raise ValueError("Signing authorities must use distinct keys")
        if (
            not isinstance(self.positions, tuple)
            or len(self.positions) != 2
            or not all(isinstance(p, Position) for p in self.positions)
            or {p.slot for p in self.positions} != {"R1", "W1"}
        ):
            raise ValueError("Expected one R1 and one W1")
        first, second = self.positions
        if first.physical_id == second.physical_id:
            raise ValueError("Positions must be physically distinct")
        if first.slot == "W1":
            object.__setattr__(self, "positions", (second, first))

    @classmethod
    def new(
        cls,
        *,
        cloud_fingerprint: str,
        desk_fingerprint: str,
        rescue_id: str,
        walk_in_id: str,
    ) -> "Manifest":
        return cls(
            "DEMO7",
            secrets.token_hex(6),
            cloud_fingerprint,
            desk_fingerprint,
            (Position("R1", "cloud", rescue_id), Position("W1", "desk", walk_in_id)),
        )

    def canonical_bytes(self) -> bytes:
        return json.dumps(asdict(self), sort_keys=True, separators=(",", ":")).encode(
            "utf-8"
        )

    @property
    def digest(self) -> str:
        return hashlib.sha256(self.canonical_bytes()).hexdigest()

    @classmethod
    def from_json(cls, data: bytes) -> "Manifest":
        if len(data) > 4096:
            raise ValueError("Manifest too large")
        try:
            fields = json.loads(data.decode("utf-8"), object_pairs_hook=_unique_fields)
            if not isinstance(fields, dict) or not isinstance(
                fields.get("positions"), list
            ):
                raise ValueError("Expected a manifest with a positions list")
            fields["positions"] = tuple(
                Position(**item) for item in fields["positions"]
            )
            return cls(**fields)
        except (TypeError, RecursionError) as exc:
            raise ValueError("Invalid manifest structure") from exc


@dataclass(frozen=True, slots=True, kw_only=True)
class ApprovedShift:
    """Match digests supplied by separately authenticated cloud and desk sessions."""

    manifest: Manifest
    cloud_digest: str
    desk_digest: str

    def __post_init__(self) -> None:
        expected = self.manifest.digest
        if self.cloud_digest != expected or self.desk_digest != expected:
            raise ValueError("Both approvals must match the manifest")
