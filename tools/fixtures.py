"""Reproducible handoff inputs for local tests."""

import base64
import hashlib
import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import NAMESPACE_URL, UUID, uuid5

VECTORS = Path(__file__).resolve().parents[1] / "tests/vectors/handoff.json"


def _digest(value: object) -> str:
    data = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class Manifest:
    shift: str
    cloud_fingerprint: str
    desk_fingerprint: str
    site: str = "DEMO7"
    positions: tuple[tuple[str, str], ...] = (("R1", "cloud"), ("W1", "desk"))

    @property
    def digest(self) -> str:
        return _digest(asdict(self))


@dataclass
class Clock:
    _now: datetime = datetime(2026, 12, 18, 20, 30, tzinfo=UTC)

    def now(self) -> datetime:
        return self._now

    def advance(self, delta: timedelta) -> None:
        if delta < timedelta():
            raise ValueError("The fixture clock cannot move backwards")
        self._now += delta


@dataclass(frozen=True)
class Trial:
    manifest: Manifest
    ticket: str
    clock: Clock
    cloud: Path
    desk: Path

    def actor(self, index: int) -> str:
        if index < 0:
            raise ValueError("Expected a nonnegative actor index")
        return "team-" + _digest([self.manifest.shift, index])[:16]

    def request_id(self, index: int) -> UUID:
        return uuid5(NAMESPACE_URL, f"basera:test:{self.actor(index)}:R1")


def _manifest(seed: str) -> Manifest:
    messages = json.loads(VECTORS.read_text(encoding="utf-8"))["messages"]

    def fingerprint(kind: str) -> str:
        encoded: str = messages[kind]["spki"]
        der = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
        return hashlib.sha256(der).hexdigest()

    return Manifest(_digest([seed, "shift"])[:12], fingerprint("P1"), fingerprint("A1"))


@contextmanager
def trial(
    seed: str, *, root: Path, mode: str, clock: Clock | None = None
) -> Iterator[Trial]:
    """Create separate on-disk databases so each worker can open its own connection."""
    if (
        mode != "test"
        or os.environ.get("BASERA_MODE", "test") != "test"
        or "AWS_LAMBDA_FUNCTION_NAME" in os.environ
    ):
        raise RuntimeError("Synthetic trials require test mode")
    if not seed.strip():
        raise ValueError("A nonempty seed is required")
    manifest = _manifest(seed)
    with TemporaryDirectory(dir=root, prefix=".run-") as folder:
        cloud, desk = (Path(folder) / name for name in ("cloud.db", "desk.db"))
        for path in (cloud, desk):
            with closing(sqlite3.connect(path)) as db, db:
                db.execute(
                    "CREATE TABLE fixture_shift (shift TEXT PRIMARY KEY, digest TEXT NOT NULL)"
                )
                db.execute(
                    "INSERT INTO fixture_shift VALUES (?, ?)",
                    (manifest.shift, manifest.digest),
                )
        yield Trial(
            manifest, _digest([seed, "ticket"])[:24], clock or Clock(), cloud, desk
        )
