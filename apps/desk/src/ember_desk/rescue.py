"""Verify again inside the write transaction, regardless of preview state."""

import sqlite3
from dataclasses import dataclass, field

from ember_protocol import MessageError, verify_pass, verify_receipt
from ember_protocol.signatures import Signer, verifier

from .admission import Action, Desk
from .ledger import ledger


@dataclass(frozen=True)
class Result:
    state: str
    context: tuple[str, str, str] | None = None
    receipt: str | None = field(default=None, repr=False)


class Rescue:
    def __init__(self, desk: Desk, cloud_key: bytes, desk_key: bytes, signer: Signer):
        self.desk = desk
        self.cloud = verifier(desk.active, "P1", cloud_key)
        self.local = verifier(desk.active, "A1", desk_key)
        self.signer = signer

    def preview(self, action: Action, code: str) -> Result:
        return self._review(action, code, False)

    def confirm(self, action: Action, code: str) -> Result:
        return self._review(action, code, True)

    def _review(self, action: Action, code: str, write: bool) -> Result:
        desk = self.desk
        desk._check(action, write=write)
        with ledger(desk.path, desk.active, write=write) as db:
            desk._check(action, write=write)
            try:
                msg = verify_pass(code, active=desk.active, verify_cloud=self.cloud)
            except MessageError:
                return Result("review")
            context = (msg.site, msg.shift, msg.slot)
            row = db.execute(
                "SELECT ticket FROM visits WHERE site=? AND shift=? AND slot=?", context
            ).fetchone()
            if row and row[0] != msg.ticket:
                return Result("contact_control")
            if not write:
                return Result("already_recorded" if row else "ready", context)
            if row:
                saved = db.execute(
                    "SELECT token FROM receipts WHERE ticket=?", (msg.ticket,)
                ).fetchone()
                if not saved:
                    raise sqlite3.IntegrityError("Receipt missing")
                receipt = str(saved[0])
            else:
                receipt = self.signer.sign(msg.ticket)
            verify_receipt(
                receipt,
                active=desk.active,
                verify_desk=self.local,
                expected_ticket=msg.ticket,
            )
            desk._check(action, write=True)
            if not row:
                db.execute("INSERT INTO visits VALUES(?,?,?,?)", msg.handoff_id)
                db.execute(
                    "INSERT INTO receipts(ticket,token) VALUES(?,?)",
                    (msg.ticket, receipt),
                )
            return Result("existing" if row else "recorded", context, receipt)
