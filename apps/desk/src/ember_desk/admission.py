"""Local caretaker operations, independent of network availability."""

import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from time import monotonic

from ember_protocol import ApprovedShift

from .ledger import check_startup, ledger


@dataclass(frozen=True, slots=True)
class Action:
    origin: str
    token: str = field(repr=False)
    confirmed: bool = False


class Desk:
    def __init__(
        self,
        path: Path,
        active: ApprovedShift,
        *,
        clock: Callable[[], float] = monotonic,
    ):
        check_startup(path, active)
        self.path = path
        self.active = active
        self._clock = clock
        self._secret = secrets.token_urlsafe(32)
        self._until = clock() + 900

    @property
    def local_token(self) -> str:
        """For the trusted console only. Never expose over HTTP."""
        return self._secret

    def _check(self, action: Action, *, write: bool = False) -> None:
        if (
            action.origin != "http://localhost:8765"
            or not action.token.isascii()
            or not secrets.compare_digest(self._secret, action.token)
            or self._clock() >= self._until
            or (write and action.confirmed is not True)
        ):
            raise PermissionError("Caretaker confirmation required")

    def walk_in_available(self, action: Action) -> bool:
        self._check(action)
        with ledger(self.path, self.active) as db:
            return db.execute("SELECT 1 FROM visits WHERE slot='W1'").fetchone() is None

    def walk_in(self, action: Action) -> str:
        self._check(action, write=True)
        m = self.active.manifest
        with ledger(self.path, self.active, write=True) as db:
            self._check(action, write=True)
            result = db.execute(
                "INSERT INTO visits(site,shift,slot) VALUES(?,?,'W1') ON CONFLICT(site,shift,slot) DO NOTHING",
                (m.site, m.shift),
            )
            return "recorded" if result.rowcount == 1 else "occupied"
