"""Disposable, pipe-only service for the local browser trial."""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from typing import Any

from ember_desk.admission import Action, Desk
from ember_desk.ledger import ledger, provision
from ember_desk.outbox import Outbox
from ember_desk.rescue import Rescue
from ember_desk.signing import ReceiptSigner
from test_dispatch import ORIGIN, Site, create_table, dispatch, request


class Run:
    def __init__(self, site: Site, root: Path):
        self.site = site
        self.started = monotonic()
        site.open()
        self.api = dispatch(site)
        self.control = site.grant("control")
        self.phone = site.grant("relay")
        self.delivery = site.grant("delivery")
        self.claim = self.api.claim(site.grant("dispatch"), ORIGIN, request(site))
        trust = site.shift.trust
        path = root / (site.shift.m.shift + ".db")
        provision(path, trust.active)
        self.desk = Desk(path, trust.active)
        self.action = Action("http://localhost:8765", self.desk.local_token, True)
        self.rescue = Rescue(
            self.desk,
            trust.cloud_spki,
            trust.desk_spki,
            ReceiptSigner(trust.active, site.desk),
        )
        assert self.rescue.preview(self.action, self.claim["passCode"]).state == "ready"
        self.online = True
        self.mobile = True
        self.box = Outbox(self.desk, self.send)
        assert self.box.state()["delivery"] == "none" and self.desk.walk_in_available(
            self.action
        )

    def send(self, path: str, data: dict[str, str]) -> tuple[int, object]:
        if not self.online:
            raise TimeoutError
        if path == "receipts":
            return 200, self.api.arrive(self.delivery, ORIGIN, data["receipt"])
        return 200, self.api.reconcile(
            self.delivery,
            ORIGIN,
            data["ticket"],
            data["digest"],
            int(data["arrivedAt"]),
        )

    def step(self, op: str, code: str) -> object:
        self.site.now = 1000 + int(monotonic() - self.started)
        if op == "status":
            return self.api.status(self.control, ORIGIN, self.claim["ref"])
        if op in ("cut", "both"):
            self.online = False
            self.mobile = op == "cut"
            return True
        if op == "commit":
            assert not self.online
            result = self.rescue.confirm(self.action, self.claim["passCode"])
            assert result.state == "recorded" and result.receipt
            return result.receipt
        if op == "relay":
            assert self.mobile
            return self.api.arrive(self.phone, ORIGIN, code)["arrivedAt"]
        if op == "restore":
            self.online = True
            return self.box.retry(self.action)["arrivedAt"]
        if op == "inspect":
            self.box.tick()
            with ledger(self.desk.path, self.desk.active) as db:
                visits = db.execute("SELECT slot FROM visits").fetchall()
                assert visits == [("R1",)]
                pending = db.execute("SELECT sum(pending) FROM receipts").fetchone()[0]
            row = self.api.store.read(self.api.key)
            return dict(
                visits=len(visits),
                pending=pending,
                arrival=row.get("arrivedAt"),
                synced=self.box.state()["synced"],
            )
        raise ValueError("Unknown trial operation")


def main() -> None:
    from importlib import import_module

    boto3 = import_module("boto3")
    moto = import_module("moto")
    with moto.mock_aws(), TemporaryDirectory(dir=".runtime") as temp:
        db = boto3.client(
            "dynamodb",
            region_name="ap-south-1",
            aws_access_key_id="testing",
            aws_secret_access_key="testing",
        )
        trials = []
        for n in range(11):
            table = f"trial-{n}"
            create_table(db, table)
            trials.append(Run(Site(db, table), Path(temp)))
        assert len({r.site.shift.m.shift for r in trials}) == 11
        for line in sys.stdin:
            command: dict[str, Any] = json.loads(line)
            op = command["op"]
            result = (
                [r.step("status", "") for r in trials]
                if op == "status"
                else trials[command["index"]].step(op, command.get("code", ""))
            )
            print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
