"""One actor-scoped request mapping and one rescue allocation per shift."""

import secrets
from dataclasses import dataclass
from uuid import UUID

from ember_protocol import verify_pass, verify_receipt
from ember_protocol.signatures import verifier

from .access import Principal, fields
from .shift import Shift, values
from .signing import PassSigner


class Conflict(Exception):
    pass


class Unavailable(Exception):
    pass


class SigningPending(Unavailable):
    pass


@dataclass(frozen=True)
class Claim:
    request: str
    site: str
    shift: str
    slot: str


class Dispatch:
    def __init__(self, shift: Shift, signer: PassSigner):
        self.shift = shift
        self.store = shift.store
        self.signer = signer
        self.key = fields(pk="SHIFT#" + shift.m.site + "#" + shift.m.shift, sk="R1")
        self.verify = verifier(shift.trust.active, "P1", shift.trust.cloud_spki)

    def _reserve(self, actor: Principal, claim: Claim) -> dict[str, str]:
        uid = UUID(claim.request)
        if str(uid) != claim.request or uid.version != 4:
            raise ValueError("Canonical request UUID required")
        request = fields(pk="ACTOR#" + actor.actor, sk="REQUEST#" + claim.request)
        m = self.shift.m

        def recover() -> dict[str, str] | None:
            mapping = self.store.read(request)
            if not mapping:
                return None
            if (
                mapping["siteId"],
                mapping["shiftId"],
                mapping["slotId"],
                mapping["team"],
            ) != (claim.site, claim.shift, claim.slot, actor.team) or mapping[
                "digest"
            ] != m.digest:
                raise Conflict
            row = self.store.read(self.key)
            if (
                not row
                or row["ticket"] != mapping["ticket"]
                or row["owner"] != actor.actor
                or row["team"] != actor.team
            ):
                raise Unavailable
            return row

        existing = recover()
        if existing:
            return existing
        if (claim.site, claim.shift, claim.slot) != (m.site, m.shift, "R1"):
            raise ValueError("Invalid shift context")
        now = int(self.store.clock())
        shared = fields(
            ticket=secrets.token_hex(12),
            owner=actor.actor,
            team=actor.team,
            digest=m.digest,
            siteId=m.site,
            shiftId=m.shift,
            slotId="R1",
            created=now,
        )
        slot = self.key | shared | fields(phase="PENDING", ref=secrets.token_hex(6))
        items = [self.shift.guard(now)]
        for row in (request | shared, slot):
            items.append(
                {
                    "Put": {
                        "TableName": self.store.table,
                        "Item": row,
                        "ConditionExpression": "attribute_not_exists(pk)",
                    }
                }
            )
        try:
            self.store.db.transact_write_items(TransactItems=items)
        except Exception:
            existing = recover()
            if existing:
                return existing
            if self.store.read(self.key):
                # A concurrent retry may have committed between the two reads.
                existing = recover()
                if existing:
                    return existing
                raise Conflict from None
            raise Unavailable from None
        return {k: next(iter(v.values())) for k, v in slot.items()}

    def claim(self, token: str, origin: str, claim: Claim) -> dict[str, str]:
        actor = self.shift.sessions.authorize(token, origin, "claim")
        row = self._reserve(actor, claim)
        if row["phase"] == "PENDING":
            try:
                code = self.signer.sign(row["ticket"])
                self._check(code, row["ticket"])
                self.store.db.update_item(
                    TableName=self.store.table,
                    Key=self.key,
                    ConditionExpression="ticket = :ticket AND phase = :pending AND attribute_not_exists(passCode)",
                    UpdateExpression="SET passCode = :code, phase = :issued, issuedAt = :now",
                    ExpressionAttributeValues=values(
                        ticket=row["ticket"],
                        pending="PENDING",
                        code=code,
                        issued="ISSUED",
                        now=int(self.store.clock()),
                    ),
                )
            except Exception:
                # A timeout can follow a successful write, or another signer won.
                pass
        return self._pass(actor, row["ticket"])

    def _check(self, code: str, ticket: str) -> None:
        if (
            verify_pass(
                code, active=self.shift.trust.active, verify_cloud=self.verify
            ).ticket
            != ticket
        ):
            raise Unavailable

    def _pass(self, actor: Principal, ticket: str) -> dict[str, str]:
        row = self.store.read(self.key)
        if (
            not row
            or row["ticket"] != ticket
            or row["team"] != actor.team
            or row["digest"] != self.shift.m.digest
        ):
            raise LookupError
        if row["phase"] == "PENDING":
            raise SigningPending
        if row["phase"] != "ISSUED":
            raise Unavailable
        self._check(row["passCode"], ticket)
        return {k: row[k] for k in ("ticket", "ref", "passCode", "issuedAt")}

    def retrieve(self, token: str, origin: str, ticket: str) -> dict[str, str]:
        return self._pass(self.shift.sessions.authorize(token, origin, "pass"), ticket)

    def arrive(self, token: str, origin: str, receipt: str) -> dict[str, object]:
        actor = self.shift.sessions.authorize(token, origin, "receipt")
        trust = self.shift.trust
        if actor.role == "delivery" and actor.actor != self.shift.desk:
            raise PermissionError
        row = self.store.read(self.key)
        if (
            not row
            or row["digest"] != self.shift.m.digest
            or (actor.role == "relay" and row["team"] != actor.team)
        ):
            raise LookupError
        msg = verify_receipt(
            receipt,
            active=trust.active,
            verify_desk=verifier(trust.active, "A1", trust.desk_spki),
            expected_ticket=row["ticket"],
        )
        if msg.handoff_id != (
            row["siteId"],
            row["shiftId"],
            row["slotId"],
            row["ticket"],
        ):
            raise Conflict
        if row["phase"] == "ISSUED":
            try:
                self.store.db.update_item(
                    TableName=self.store.table,
                    Key=self.key,
                    ConditionExpression="phase = :issued AND ticket = :ticket AND digest = :digest AND attribute_not_exists(arrivedAt)",
                    UpdateExpression="SET phase = :done, arrivedAt = :now",
                    ExpressionAttributeValues=values(
                        issued="ISSUED",
                        ticket=msg.ticket,
                        digest=self.shift.m.digest,
                        done="ARRIVED",
                        now=int(self.store.clock()),
                    ),
                )
            except Exception:
                # A competing uploader or a lost response may have committed.
                latest = self.store.read(self.key)
                if latest.get("phase") != "ARRIVED":
                    raise Unavailable from None
            else:
                latest = self.store.read(self.key)
            row = latest
        if (
            row.get("phase") != "ARRIVED"
            or row.get("ticket") != msg.ticket
            or row.get("digest") != self.shift.m.digest
        ):
            raise Conflict
        return dict(
            site=msg.site,
            shift=msg.shift,
            slot=msg.slot,
            ticket=msg.ticket,
            state="ARRIVED",
            arrivedAt=int(row["arrivedAt"]),
        )

    def status(self, token: str, origin: str, reference: str) -> dict[str, object]:
        actor = self.shift.sessions.authorize(token, origin, "status")
        row = self.store.read(self.key)
        if (
            not row
            or reference not in (row["ref"], row["ticket"])
            or row["digest"] != self.shift.m.digest
            or (actor.role != "control" and row["team"] != actor.team)
        ):
            raise LookupError
        state = self.store.read(self.shift.key)
        if state.get("digest") != self.shift.m.digest:
            raise Unavailable
        return {
            "ref": row["ref"],
            "team": row["team"],
            "state": row["phase"],
            "created": int(row["created"]),
            "issued": int(row["issuedAt"]) if "issuedAt" in row else None,
            "arrived": int(row["arrivedAt"]) if "arrivedAt" in row else None,
            "lastContact": int(state["contact"]) if "contact" in state else None,
            "fresh": self.shift.fresh(state),
            "checked": int(self.store.clock()),
        }

    def reconcile(
        self, token: str, origin: str, ticket: str, digest: str, arrived: int
    ) -> dict[str, object]:
        actor = self.shift.sessions.authorize(token, origin, "reconcile")
        m = self.shift.m
        if actor.actor != self.shift.desk or digest != m.digest:
            raise PermissionError
        row = self.store.read(self.key)
        if (
            row.get("ticket") != ticket
            or row.get("phase") != "ARRIVED"
            or row.get("arrivedAt") != str(arrived)
        ):
            raise Conflict
        self.store.db.update_item(
            TableName=self.store.table,
            Key=self.key,
            ConditionExpression="digest = :digest AND phase = :done AND ticket = :ticket AND arrivedAt = :ack",
            UpdateExpression="SET reconciledAt = :ack",
            ExpressionAttributeValues=values(
                digest=digest, done="ARRIVED", ticket=ticket, ack=arrived
            ),
        )
        return dict(
            site=m.site,
            shift=m.shift,
            slot="R1",
            ticket=ticket,
            state="ARRIVED",
            arrivedAt=arrived,
            reconciled=True,
        )
