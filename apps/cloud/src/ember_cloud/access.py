"""Server-issued capabilities. Never accept a role or team from a request."""

import hashlib
import re
import secrets
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Protocol

type Item = dict[str, dict[str, str]]


class Dynamo(Protocol):
    def get_item(self, **kwargs: object) -> Mapping[str, Item]: ...
    def put_item(self, **kwargs: object) -> object: ...
    def update_item(self, **kwargs: object) -> object: ...
    def transact_write_items(self, **kwargs: object) -> object: ...


def fields(**values: str | int) -> Item:
    return {
        key: {"N" if isinstance(v, int) else "S": str(v)} for key, v in values.items()
    }


@dataclass(frozen=True)
class Store:
    db: Dynamo
    table: str
    clock: Callable[[], float] = time.time

    def read(self, key: Item) -> dict[str, str]:
        row = self.db.get_item(TableName=self.table, Key=key, ConsistentRead=True).get(
            "Item", {}
        )
        return {k: next(iter(v.values())) for k, v in row.items()}


@dataclass(frozen=True)
class Principal:
    actor: str
    role: str
    team: str


_ALLOWED = {
    "dispatch": {"claim", "pass", "status"},
    "relay": {"pass", "receipt"},
    "delivery": {"receipt", "reconcile"},
    "control": {"status", "close"},
    "desk": {"ready"},
}


def session_key(token: str) -> Item:
    if not re.fullmatch("[A-Za-z0-9_-]{43}", token):
        raise PermissionError
    return fields(
        pk="SESSION#" + hashlib.sha256(token.encode()).hexdigest(), sk="GRANT"
    )


class Sessions:
    def __init__(self, store: Store, origin: str, digest: str):
        if not re.fullmatch(r"https://[a-z0-9.-]+", origin) or not re.fullmatch(
            "[0-9a-f]{64}", digest
        ):
            raise ValueError("Invalid origin or digest")
        self.origin = origin
        self.store = store
        self.digest = digest

    def issue(self, principal: Principal) -> str:
        """Trusted enrollment only, after independently authenticating the actor."""
        if principal.role not in _ALLOWED or not all(
            re.fullmatch("[A-Za-z0-9_-]{1,40}", v)
            for v in (principal.actor, principal.team)
        ):
            raise ValueError("Invalid enrollment")
        token = secrets.token_urlsafe(32)
        ttl = 60 if principal.role == "desk" else 7200
        self.store.db.put_item(
            TableName=self.store.table,
            Item=session_key(token)
            | fields(
                actor=principal.actor,
                team=principal.team,
                actorRole=principal.role,
                digest=self.digest,
                expires=int(self.store.clock()) + ttl,
            ),
            ConditionExpression="attribute_not_exists(pk)",
        )
        return token

    def authorize(self, token: str, origin: str, operation: str) -> Principal:
        if origin != self.origin:
            raise PermissionError
        item = self.store.read(session_key(token))
        if (
            not item
            or item["digest"] != self.digest
            or self.store.clock() >= int(item["expires"])
            or operation not in _ALLOWED.get(item["actorRole"], set())
        ):
            raise PermissionError
        return Principal(item["actor"], item["actorRole"], item["team"])
