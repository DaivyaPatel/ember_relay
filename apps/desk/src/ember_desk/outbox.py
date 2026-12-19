"""Durable scheduling for the single R1 receipt. No network I/O under lock."""

import random
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass
from threading import Event

from .admission import Action, Desk
from .ledger import ledger

type Transport = Callable[[str, dict[str, str]], tuple[int, object]]
_SCHEMA = """CREATE TABLE IF NOT EXISTS delivery(
 ticket TEXT PRIMARY KEY REFERENCES receipts(ticket),
 attempts INTEGER NOT NULL DEFAULT 0, due REAL NOT NULL DEFAULT 0,
 reason TEXT NOT NULL DEFAULT 'pending', ack INTEGER, synced INTEGER DEFAULT 0,
 contact INTEGER) WITHOUT ROWID"""


@dataclass
class Outbox:
    desk: Desk
    send: Transport
    clock: Callable[[], float] = time.time
    jitter: Callable[[], float] = random.random

    def __post_init__(self) -> None:
        with ledger(self.desk.path, self.desk.active, write=True) as db:
            db.execute(_SCHEMA)

    def state(self) -> dict[str, object]:
        with ledger(self.desk.path, self.desk.active) as db:
            row = db.execute(
                "SELECT pending,reason,ack,contact,synced FROM receipts LEFT JOIN delivery USING(ticket)"
            ).fetchone()
        if not row:
            return {"delivery": "none", "lastContact": None}
        return {
            "delivery": "confirmed" if not row[0] else row[1] or "pending",
            "arrivedAt": row[2],
            "lastContact": row[3],
            "synced": bool(row[4]),
        }

    def retry(self, action: Action) -> dict[str, object]:
        self.desk._check(action, write=True)
        self.tick(manual=True)
        return self.state()

    def tick(self, *, manual: bool = False) -> None:
        desk = self.desk
        m = desk.active.manifest
        now = self.clock()
        with ledger(desk.path, desk.active, write=True) as db:
            row = db.execute("""SELECT r.ticket,r.token,d.attempts,d.due,d.ack,r.pending FROM receipts r
            LEFT JOIN delivery d USING(ticket) WHERE r.pending=1 OR d.synced=0""").fetchone()
            if not row or (not manual and row[3] and (row[3] < 0 or row[3] > now)):
                return
            ticket, receipt, old, _, ack, pending = row
            attempt = (old or 0) + 1
            delay = min(600, 10 * 2 ** min(6, attempt - 1)) * (
                0.75 + 0.25 * self.jitter()
            )
            db.execute(
                """INSERT INTO delivery(ticket,attempts,due) VALUES(?,?,?)
              ON CONFLICT(ticket) DO UPDATE SET attempts=excluded.attempts,due=excluded.due""",
                (ticket, attempt, now + delay),
            )
        path = "receipts" if pending else "reconcile"
        payload = (
            {"receipt": receipt}
            if pending
            else {"ticket": ticket, "digest": m.digest, "arrivedAt": str(ack)}
        )
        try:
            status, data = self.send(path, payload)
        except (OSError, ValueError):
            status, data = 0, None
        contact = int(self.clock()) if status else None
        reason = "transport"
        if status in (401, 403):
            reason = "session"
        elif status == 429:
            reason = "throttled"
        elif status >= 500:
            reason = "unavailable"
        elif status:
            reason = "review"
        expected = {
            "site": m.site,
            "shift": m.shift,
            "slot": "R1",
            "ticket": ticket,
            "state": "ARRIVED",
        }
        valid = (
            status == 200
            and isinstance(data, dict)
            and all(data.get(k) == v for k, v in expected.items())
            and type(data.get("arrivedAt")) is int
            and 0 < data["arrivedAt"] < 2**63
        )
        with ledger(desk.path, desk.active, write=True) as db:
            if valid and isinstance(data, dict) and pending:
                db.execute(
                    "UPDATE receipts SET pending=0 WHERE ticket=? AND token=? AND pending=1",
                    (ticket, receipt),
                )
                if db.execute("SELECT changes()").fetchone()[0]:
                    db.execute(
                        "UPDATE delivery SET ack=?,contact=?,attempts=0,due=0,reason='confirmed' WHERE ticket=?",
                        (data["arrivedAt"], contact, ticket),
                    )
            elif (
                valid
                and isinstance(data, dict)
                and data["arrivedAt"] == ack
                and data.get("reconciled") is True
            ):
                db.execute(
                    "UPDATE delivery SET synced=1,contact=?,reason='confirmed' WHERE ticket=? AND ack=?",
                    (contact, ticket, ack),
                )
            else:
                db.execute(
                    """UPDATE delivery SET reason=?,contact=coalesce(?,contact),
                    due=CASE WHEN ? THEN -1 ELSE due END WHERE ticket=? AND attempts=? AND synced=0 AND ack IS ?""",
                    (
                        reason,
                        contact,
                        reason in ("session", "review"),
                        ticket,
                        attempt,
                        ack,
                    ),
                )

    def run(self, stop: Event) -> None:
        while not stop.wait(5):
            try:
                self.tick()
            except (sqlite3.Error, ValueError):
                # Retain pending evidence. Startup and manual checks surface storage errors.
                continue
