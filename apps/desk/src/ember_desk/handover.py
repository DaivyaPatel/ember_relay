"""Read-only operator handover for one approved shift."""

from dataclasses import dataclass, field
from typing import Literal

from .admission import Action, Desk
from .ledger import ledger


@dataclass(frozen=True)
class DispatchRecord:
    """Trusted allocation snapshot. Keep the full ticket in memory only."""

    digest: str
    ticket: str = field(repr=False)
    phase: Literal["PENDING", "ISSUED", "ARRIVED"]


@dataclass(frozen=True)
class Summary:
    dispatch: Literal["unknown", "reserved", "issued", "confirmed"]
    walk_in_recorded: bool | None
    rescue_recorded: bool | None
    locally_pending: bool | None
    reconciliation_due: bool | None
    disputed: bool | None


def summarize(
    record: DispatchRecord | None,
    *,
    desk: Desk | None = None,
    action: Action | None = None,
    reported_dispute: bool = False,
) -> Summary:
    """Do not infer a free position from missing evidence or a stale snapshot."""
    phase = record.phase if record else None
    state: Literal["unknown", "reserved", "issued", "confirmed"]
    match phase:
        case "ARRIVED":
            state = "confirmed"
        case "ISSUED":
            state = "issued"
        case "PENDING":
            state = "reserved"
        case None:
            state = "unknown"
        case _:
            raise ValueError("Unknown dispatch phase")
    if desk is None:
        return Summary(
            state, None, None, None, None, True if reported_dispute else None
        )
    if action is None:
        raise PermissionError
    desk._check(action)
    if record and record.digest != desk.active.manifest.digest:
        raise ValueError("Different shift")
    with ledger(desk.path, desk.active) as db:
        walk = db.execute("SELECT 1 FROM visits WHERE slot='W1'").fetchone() is not None
        row = db.execute("""SELECT v.ticket,r.pending FROM visits v
            LEFT JOIN receipts r USING(ticket) WHERE v.slot='R1'""").fetchone()
        delivery = None
        if (
            row
            and db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='delivery'"
            ).fetchone()
        ):
            delivery = db.execute(
                "SELECT reason,synced FROM delivery WHERE ticket=?", (row[0],)
            ).fetchone()
    dispute = reported_dispute or bool(delivery and delivery[0] == "review")
    if row is None:
        return Summary(state, walk, False, False, False, dispute or phase == "ARRIVED")
    ticket, pending = row
    if pending is None:
        return Summary(state, walk, True, None, None, True)
    if record and (
        record.ticket != ticket
        or phase == "PENDING"
        or (not pending and phase != "ARRIVED")
    ):
        dispute = True
    return Summary(
        state, walk, True, bool(pending), not (delivery and delivery[1]), dispute
    )
