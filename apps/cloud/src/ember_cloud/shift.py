"""The desk acknowledges one pinned manifest with a single-use desk grant."""

import base64

from ember_protocol.trust import TrustedKeys

from .access import Sessions, fields, session_key


def values(**attributes: str | int) -> dict[str, dict[str, str]]:
    return fields(**{":" + k: v for k, v in attributes.items()})


class Shift:
    def __init__(self, sessions: Sessions, trust: TrustedKeys, desk: str):
        self.sessions = sessions
        self.store = sessions.store
        self.trust = trust
        self.m = trust.active.manifest
        if sessions.digest != self.m.digest or not desk:
            raise ValueError("Shift enrollment mismatch")
        self.desk = desk
        self.key = fields(pk="SITE#" + self.m.site, sk="ACTIVE")

    def register(self) -> None:
        self.store.db.put_item(
            TableName=self.store.table,
            Item=self.key
            | fields(
                digest=self.m.digest,
                deskId=self.desk,
                deskKey=self.m.desk_fingerprint,
                phase="WAITING",
                manifest=self.m.canonical_bytes().decode(),
                approvedDeskDigest=self.trust.active.desk_digest,
                cloudPublic=base64.b64encode(self.trust.cloud_spki).decode(),
                deskPublic=base64.b64encode(self.trust.desk_spki).decode(),
                shiftId=self.m.shift,
            ),
            ConditionExpression="attribute_not_exists(pk)",
        )

    def ready(self, token: str, origin: str, digest: str) -> None:
        actor = self.sessions.authorize(token, origin, "ready")
        if actor.actor != self.desk or digest != self.m.digest:
            raise PermissionError
        now = int(self.store.clock())
        self.store.db.transact_write_items(
            TransactItems=[
                {
                    "Delete": {
                        "TableName": self.store.table,
                        "Key": session_key(token),
                        "ConditionExpression": "expires > :now AND digest = :digest",
                        "ExpressionAttributeValues": values(now=now, digest=digest),
                    }
                },
                {
                    "Update": {
                        "TableName": self.store.table,
                        "Key": self.key,
                        "ConditionExpression": "digest = :digest AND deskId = :desk AND deskKey = :key AND phase <> :closed AND (attribute_not_exists(contact) OR contact <= :now)",
                        "UpdateExpression": "SET phase = :open, contact = :now",
                        "ExpressionAttributeValues": values(
                            now=now,
                            digest=digest,
                            desk=self.desk,
                            key=self.m.desk_fingerprint,
                            closed="CLOSED",
                            open="OPEN",
                        ),
                    }
                },
            ]
        )

    def close(self, token: str, origin: str) -> None:
        self.sessions.authorize(token, origin, "close")
        table = self.store.table
        self.store.db.transact_write_items(
            TransactItems=[
                {
                    "ConditionCheck": {
                        "TableName": table,
                        "Key": fields(
                            pk="SHIFT#" + self.m.site + "#" + self.m.shift, sk="R1"
                        ),
                        "ConditionExpression": "attribute_not_exists(pk) OR (digest = :digest AND phase = :done AND reconciledAt = arrivedAt)",
                        "ExpressionAttributeValues": values(
                            digest=self.m.digest, done="ARRIVED"
                        ),
                    }
                },
                {
                    "Update": {
                        "TableName": table,
                        "Key": self.key,
                        "ConditionExpression": "digest = :digest AND phase = :open",
                        "UpdateExpression": "SET phase = :closed",
                        "ExpressionAttributeValues": values(
                            digest=self.m.digest, open="OPEN", closed="CLOSED"
                        ),
                    }
                },
            ]
        )

    def fresh(self, row: dict[str, str]) -> bool:
        return (
            row.get("digest") == self.m.digest
            and row.get("phase") == "OPEN"
            and 0 <= self.store.clock() - int(row["contact"]) < 300
        )

    def guard(self, now: int) -> dict[str, object]:
        return {
            "ConditionCheck": {
                "TableName": self.store.table,
                "Key": self.key,
                "ConditionExpression": "digest = :digest AND phase = :open AND contact > :cutoff AND contact <= :now",
                "ExpressionAttributeValues": values(
                    digest=self.m.digest,
                    open="OPEN",
                    cutoff=now - 300,
                    now=now,
                ),
            }
        }
