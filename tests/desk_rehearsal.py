"""Synthetic loopback fixture. Only the parent test receives the disposable session."""

import json
import socket
import sys
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep

from ember_desk.ledger import ledger
from ember_desk.server import create_app
from outage_service import Run
from test_dispatch import Site, create_table


def main() -> None:
    uvicorn = import_module("uvicorn")
    with (
        import_module("moto").mock_aws(),
        TemporaryDirectory(dir=".runtime") as temp,
        socket.socket() as sock,
    ):
        sock.bind(("127.0.0.1", 8765))
        db = import_module("boto3").client(
            "dynamodb",
            region_name="ap-south-1",
            aws_access_key_id="testing",
            aws_secret_access_key="testing",
        )
        create_table(db, "rehearsal")
        run = Run(Site(db, "rehearsal"), Path(temp))
        run.step("cut", "")
        server = uvicorn.Server(
            uvicorn.Config(
                create_app(run.rescue, run.box), access_log=False, log_level="error"
            )
        )
        worker = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        worker.start()
        try:
            deadline = monotonic() + 10
            while not server.started:
                if not worker.is_alive() or monotonic() > deadline:
                    raise RuntimeError("Desk did not start")
                sleep(0.03)
            print(
                json.dumps(
                    dict(
                        secret=run.desk.local_token,
                        code=run.claim["passCode"],
                        ref=run.claim["ref"],
                    )
                ),
                flush=True,
            )
            for line in sys.stdin:
                command = json.loads(line)
                if command["op"] == "relay":
                    run.step("relay", command["code"])
                elif command["op"] == "restore":
                    run.step("restore", "")
                    run.box.tick()
                elif command["op"] != "inspect":
                    raise ValueError("Unknown command")
                with ledger(run.desk.path, run.desk.active) as conn:
                    slots = sorted(
                        r[0] for r in conn.execute("SELECT slot FROM visits")
                    )
                print(
                    json.dumps(
                        dict(
                            slots=slots,
                            online=run.online,
                            delivery=run.box.state()["delivery"],
                            status=run.step("status", ""),
                        )
                    ),
                    flush=True,
                )
        finally:
            server.should_exit = True
            worker.join(5)


if __name__ == "__main__":
    main()
