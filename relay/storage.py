"""Persistent outbox and receiver. Each insert commits before acknowledgement."""

import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.asymmetric import ec

from .packet import Frame, Reading, decode, identity, public_bytes


def capture(
    path: Path,
    key: ec.EllipticCurvePrivateKey,
    stamp: int,
    readings: tuple[Reading, ...],
) -> tuple[Frame, str]:
    node = identity(public_bytes(key.public_key()))
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "CREATE TABLE IF NOT EXISTS outbox(node BLOB,seq INTEGER,token TEXT, PRIMARY KEY(node,seq))"
        )
        seq = db.execute(
            "SELECT coalesce(max(seq),0)+1 FROM outbox WHERE node=?", (node,)
        ).fetchone()[0]
        frame = Frame(node, seq, stamp, readings)
        token = frame.sign(key)
        db.execute("INSERT INTO outbox VALUES(?,?,?)", (node, seq, token))
    return frame, token


def replay(path: Path, public: bytes, seq: int) -> tuple[Frame, str]:
    with closing(
        sqlite3.connect(path.absolute().as_uri() + "?mode=ro", uri=True)
    ) as db:
        row = db.execute(
            "SELECT token FROM outbox WHERE node=? AND seq=?", (identity(public), seq)
        ).fetchone()
        if not row:
            raise ValueError("Unknown sequence")
        frame = decode(row[0], public)
        if frame.seq != seq:
            raise ValueError("Sequence mismatch")
        return frame, row[0]


class Collision(ValueError):
    """Different valid observations carry the same sequence."""


def accept(db_path: Path, frame: Frame) -> tuple[bool, int]:
    with closing(sqlite3.connect(db_path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "CREATE TABLE IF NOT EXISTS inbox(node BLOB,seq INTEGER,body BLOB,received INTEGER,PRIMARY KEY(node,seq))"
        )
        key = (frame.node, frame.seq)
        row = db.execute(
            "SELECT body,received FROM inbox WHERE node=? AND seq=?", key
        ).fetchone()
        if row:
            if row[0] != frame.body():
                raise Collision
            return False, int(row[1])
        now = int(time.time())
        db.execute("INSERT INTO inbox VALUES(?,?,?,?)", (*key, frame.body(), now))
        return True, now


def cloud_accept(table: Any, frame: Frame) -> tuple[bool, int]:
    key = dict(pk="NODE#" + frame.node.hex(), sk=f"E1#{frame.seq:019d}")
    now = int(time.time())
    try:
        table.put_item(
            Item=dict(key, body=frame.body(), received=now),
            ConditionExpression="attribute_not_exists(pk)",
        )
        return True, now
    except table.meta.client.exceptions.ConditionalCheckFailedException:
        row = table.get_item(Key=key, ConsistentRead=True)["Item"]
        if bytes(row["body"]) != frame.body():
            raise Collision from None
        return False, int(row["received"])


def history(path: Path) -> list[str]:
    """Report interior and leading gaps without guessing the last sequence sent."""
    lines = []
    last: dict[bytes, int] = {}
    with closing(
        sqlite3.connect(path.absolute().as_uri() + "?mode=ro", uri=True)
    ) as db:
        for node, seq, size, received in db.execute(
            "SELECT node,seq,length(body),received FROM inbox ORDER BY node,seq"
        ):
            expected = last.get(node, 0) + 1
            if expected < seq:
                lines.append(f"{node.hex()}   GAP   {expected}..{seq - 1}")
            lines.append(
                f"{node.hex()}   seq {seq}   {size} bytes   received {received} Unix seconds"
            )
            last[node] = seq
    return lines or ["No frames stored"]
