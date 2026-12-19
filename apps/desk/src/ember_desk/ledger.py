"""One persistent file per approved shift. Startup never provisions a file."""

import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

from ember_protocol import ApprovedShift

_SCHEMA = """
CREATE TABLE manifest(site TEXT, shift TEXT, body BLOB NOT NULL,
 PRIMARY KEY(site,shift)) WITHOUT ROWID;
CREATE TABLE visits(site TEXT, shift TEXT, slot TEXT, ticket TEXT UNIQUE,
 PRIMARY KEY(site,shift,slot), FOREIGN KEY(site,shift) REFERENCES manifest,
 CHECK((slot='W1' AND ticket IS NULL) OR
 (slot='R1' AND ticket IS NOT NULL AND length(ticket)=24))) WITHOUT ROWID;
CREATE TABLE receipts(ticket TEXT PRIMARY KEY REFERENCES visits(ticket),
 token TEXT NOT NULL UNIQUE, pending INTEGER NOT NULL DEFAULT 1 CHECK(pending IN (0,1)))
 WITHOUT ROWID;
PRAGMA user_version=1;
"""


def provision(path: Path, active: ApprovedShift) -> None:
    m = active.manifest
    os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript("BEGIN IMMEDIATE;" + _SCHEMA)
        db.execute(
            "INSERT INTO manifest VALUES(?,?,?)", (m.site, m.shift, m.canonical_bytes())
        )


@contextmanager
def ledger(
    path: Path, active: ApprovedShift, *, write: bool = False, timeout: float = 5
) -> Iterator[sqlite3.Connection]:
    m = active.manifest
    mode = "rw" if write else "ro"
    with (
        closing(
            sqlite3.connect(
                path.absolute().as_uri() + "?mode=" + mode, uri=True, timeout=timeout
            )
        ) as db,
        db,
    ):
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        if db.execute("PRAGMA user_version").fetchone() != (1,):
            raise ValueError("Unsupported desk schema")
        if db.execute("SELECT site,shift,body FROM manifest").fetchall() != [
            (m.site, m.shift, m.canonical_bytes())
        ]:
            raise ValueError("Desk shift mismatch")
        yield db


def check_startup(path: Path, active: ApprovedShift) -> None:
    with ledger(path, active, write=True) as db:
        if (
            db.execute("PRAGMA quick_check").fetchall() != [("ok",)]
            or db.execute("PRAGMA foreign_key_check").fetchone()
        ):
            raise ValueError("Desk needs inspection")
        db.execute("SELECT slot,ticket FROM visits LIMIT 0")
        db.execute("SELECT ticket,token,pending FROM receipts LIMIT 0")
        # Force a real write so a read-only filesystem cannot report ready.
        db.execute("PRAGMA user_version=1")
        db.rollback()
