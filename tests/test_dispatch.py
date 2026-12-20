import json
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Barrier, Event, Lock
from typing import Any
from unittest.mock import Mock
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from ember_cloud.access import Principal, Sessions, Store, fields
from ember_cloud.api import handle
from ember_cloud.claims import Claim, Conflict, Dispatch, Unavailable
from ember_cloud.shift import Shift
from ember_cloud.signing import PassSigner
from ember_desk.admission import Action, Desk
from ember_desk.ledger import ledger, provision
from ember_desk.outbox import Outbox
from ember_desk.rescue import Rescue
from ember_desk.signing import ReceiptSigner
from ember_protocol import ApprovedShift, Manifest, verify_receipt
from ember_protocol.signatures import verifier
from ember_protocol.trust import TrustedKeys, fingerprint

ORIGIN = "https://staff.example"


class Site:
    def __init__(self, db: Any, table: str = "ledger"):
        self.now = 1000
        self.db = db
        self.cloud = ec.generate_private_key(ec.SECP256R1())
        self.desk = ec.generate_private_key(ec.SECP256R1())
        cloud, desk = (
            k.public_key().public_bytes(
                serialization.Encoding.DER,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            )
            for k in (self.cloud, self.desk)
        )
        m = Manifest.new(
            cloud_fingerprint=fingerprint(cloud),
            desk_fingerprint=fingerprint(desk),
            rescue_id="R",
            walk_in_id="W",
        )
        active = ApprovedShift(manifest=m, cloud_digest=m.digest, desk_digest=m.digest)
        trust = TrustedKeys(
            active=active,
            cloud_spki=cloud,
            desk_spki=desk,
            confirmed_cloud=fingerprint(cloud),
            confirmed_desk=fingerprint(desk),
        )
        self.sessions = Sessions(Store(db, table, lambda: self.now), ORIGIN, m.digest)
        self.shift = Shift(self.sessions, trust, "desk1")
        self.shift.register()

    def grant(self, role: str, actor: str = "desk1", team: str = "A") -> str:
        return self.sessions.issue(Principal(actor, role, team))

    def open(self) -> None:
        self.shift.ready(self.grant("desk"), ORIGIN, self.shift.m.digest)


def create_table(db: Any, table: str) -> None:
    db.create_table(
        TableName=table,
        KeySchema=[
            {"AttributeName": "pk", "KeyType": "HASH"},
            {"AttributeName": "sk", "KeyType": "RANGE"},
        ],
        AttributeDefinitions=[
            {"AttributeName": k, "AttributeType": "S"} for k in ("pk", "sk")
        ],
        BillingMode="PAY_PER_REQUEST",
    )


@pytest.fixture
def site() -> Iterator[Site]:
    moto = pytest.importorskip("moto")
    boto = pytest.importorskip("boto3")
    with moto.mock_aws():
        db = boto.client(
            "dynamodb",
            region_name="ap-south-1",
            aws_access_key_id="testing",
            aws_secret_access_key="testing",
        )
        create_table(db, "ledger")
        yield Site(db)


def test_shift(site: Site) -> None:
    s = site.shift
    token = site.grant("desk")
    prior = Sessions(site.sessions.store, ORIGIN, "b" * 64)
    previous = prior.issue(Principal("desk1", "desk", "A"))
    with pytest.raises(PermissionError):
        s.ready(previous, ORIGIN, s.m.digest)
    for bad, digest in [(site.grant("desk", "other"), s.m.digest), (token, "0" * 64)]:
        with pytest.raises(PermissionError):
            s.ready(bad, ORIGIN, digest)
    assert not s.fresh(s.store.read(s.key))
    s.ready(token, ORIGIN, s.m.digest)
    with pytest.raises(PermissionError):
        s.ready(token, ORIGIN, s.m.digest)
    for t in (1299, 1300, 1301):
        site.now = t
        assert s.fresh(s.store.read(s.key)) == (t < 1300)
    s.close(site.grant("control"), ORIGIN)
    with pytest.raises(site.db.exceptions.TransactionCanceledException):
        site.open()
    assert not s.fresh(s.store.read(s.key))


def dispatch(site: Site) -> Dispatch:
    client = Mock()

    def sign(**kwargs: Any) -> dict[str, object]:
        return {
            "SigningAlgorithm": "ECDSA_SHA_256",
            "Signature": site.cloud.sign(kwargs["Message"], ec.ECDSA(hashes.SHA256())),
        }

    client.sign.side_effect = sign
    trust = site.shift.trust
    return Dispatch(
        site.shift,
        PassSigner(trust.active, client, "synthetic-test-only", trust.cloud_spki),
    )


def request(site: Site) -> Claim:
    return Claim(str(uuid4()), site.shift.m.site, site.shift.m.shift, "R1")


def test_retries(site: Site) -> None:
    service = dispatch(site)
    a = site.grant("dispatch", "a")
    b = site.grant("dispatch", "b", "B")
    c = request(site)
    with pytest.raises(Unavailable):
        service.claim(a, ORIGIN, c)
    site.open()
    site.now += 299
    first = service.claim(a, ORIGIN, c)
    site.now += 601
    a = site.grant("dispatch", "a")
    b = site.grant("dispatch", "b", "B")
    assert service.claim(a, ORIGIN, c) == first
    for changed in (
        replace(c, site="OTHER"),
        replace(c, shift="old"),
        replace(c, slot="W1"),
    ):
        with pytest.raises(Conflict):
            service.claim(a, ORIGIN, changed)
    with pytest.raises(Conflict):
        service.claim(b, ORIGIN, c)
    with pytest.raises(LookupError):
        service.retrieve(b, ORIGIN, first["ticket"])
    with pytest.raises(PermissionError):
        service.retrieve(site.grant("control"), ORIGIN, first["ticket"])
    assert service.retrieve(site.grant("relay"), ORIGIN, first["ticket"]) == first


@pytest.mark.parametrize("age", [300, 301])
def test_stale(site: Site, age: int) -> None:
    site.open()
    site.now += age
    service = dispatch(site)
    with pytest.raises(Unavailable):
        service.claim(site.grant("dispatch"), ORIGIN, request(site))
    assert not service.store.read(service.key)


def test_close_at_transaction(site: Site) -> None:
    site.open()
    service = dispatch(site)
    real = site.db.transact_write_items

    def close_first(**kwargs: Any) -> None:
        site.db.transact_write_items = real
        site.shift.close(site.grant("control"), ORIGIN)
        real(**kwargs)

    site.db.transact_write_items = close_first
    with pytest.raises(Unavailable):
        service.claim(site.grant("dispatch"), ORIGIN, request(site))
    assert not service.store.read(service.key)


def serialize_provider(site: Site) -> None:
    # Moto shares mutable in-process state. Serialize individual provider calls
    # only, never a full application operation or the signing step.
    lock = Lock()

    def serialized(fn: Any) -> Any:
        def call(**kwargs: Any) -> Any:
            with lock:
                return fn(**kwargs)

        return call

    for name in ("transact_write_items", "update_item", "get_item"):
        setattr(site.db, name, serialized(getattr(site.db, name)))


@pytest.mark.parametrize("same", [False, True])
def test_competition(site: Site, same: bool) -> None:
    site.open()
    service = dispatch(site)
    serialize_provider(site)
    tokens = [site.grant("dispatch", str(i), str(i)) for i in range(32)]
    shared = request(site)
    start = Barrier(32, timeout=15)

    def reserve(i: int) -> str:
        start.wait()
        try:
            return service.claim(
                tokens[0 if same else i], ORIGIN, shared if same else request(site)
            )["passCode"]
        except Conflict:
            return "conflict"

    with ThreadPoolExecutor(32) as pool:
        results = Counter(pool.map(reserve, range(32)))
    assert results.pop("conflict", 0) == (0 if same else 31)
    assert list(results.values()) == ([32] if same else [1])
    rows = site.db.scan(TableName="ledger", ConsistentRead=True)["Items"]
    (mapping,) = [r for r in rows if r["pk"]["S"].startswith("ACTOR#")]
    (slot,) = [r for r in rows if r["sk"]["S"] == "R1"]
    assert slot["ticket"] == mapping["ticket"] and slot["passCode"]["S"] in results


@pytest.mark.parametrize("point", ["transaction", "sign", "signed", "saved"])
def test_lost_response(site: Site, point: str) -> None:
    site.open()
    service = dispatch(site)
    a = site.grant("dispatch")
    c = request(site)
    obj, name = {
        "transaction": (site.db, "transact_write_items"),
        "sign": (service.signer, "sign"),
        "signed": (site.db, "update_item"),
        "saved": (site.db, "update_item"),
    }[point]
    real = getattr(obj, name)

    def timeout(*args: Any, **kwargs: Any) -> None:
        if point in ("transaction", "saved"):
            real(*args, **kwargs)
        raise TimeoutError

    setattr(obj, name, timeout)
    if point in ("transaction", "saved"):
        assert service.claim(a, ORIGIN, c)["passCode"]
    else:
        with pytest.raises(Unavailable):
            service.claim(a, ORIGIN, c)
    committed = service.store.read(service.key)
    setattr(obj, name, real)
    result = service.claim(a, ORIGIN, c)
    assert committed["ticket"] == result["ticket"]
    assert result == service.claim(a, ORIGIN, c)


def test_staff_http(site: Site) -> None:
    service = dispatch(site)

    def call(
        role: str, route: str, body: dict[str, str], ticket: str = "", team: str = "A"
    ) -> tuple[object, Any]:
        event: dict[str, object] = {
            "routeKey": route,
            "headers": {
                "authorization": "Bearer " + site.grant(role, "desk1", team),
                "origin": ORIGIN,
            },
            "body": json.dumps(body),
            "pathParameters": {"ticket": ticket},
        }
        response = handle(service, event)
        return response["statusCode"], json.loads(str(response["body"]))

    digest = {"digest": site.shift.m.digest}
    assert call("dispatch", "POST /ready", digest)[0] == 403
    assert call("desk", "POST /ready", digest)[0] == 200
    body = dict(
        requestId=str(uuid4()),
        site=site.shift.m.site,
        shift=site.shift.m.shift,
        slot="R1",
    )
    assert call("control", "POST /claims", body)[0] == 403
    code, result = call("dispatch", "POST /claims", body)
    assert code == 200
    get = "GET /claims/{ticket}"
    before = service.store.read(service.key)
    assert call("control", get, {}, "missing")[0] == 404
    assert call("dispatch", get, {}, result["ref"], "B")[0] == 404
    assert call("relay", "GET /passes/{ticket}", {}, result["ticket"], "B")[0] == 404
    assert call("relay", "GET /passes/{ticket}", {}, result["ticket"]) == (200, result)
    site.now += 300
    status, summary = call("control", get, {}, result["ref"])
    assert status == 200 and summary["state"] == "ISSUED" and not summary["fresh"]
    assert summary["lastContact"] == 1000
    assert result["ticket"] not in str(summary) and result["passCode"] not in str(
        summary
    )
    assert service.store.read(service.key) == before
    site.db.update_item(
        TableName="ledger",
        Key=service.key,
        UpdateExpression="SET phase = :p, arrivedAt = :t",
        ExpressionAttributeValues=fields(**{":p": "ARRIVED"}) | fields(**{":t": 1300}),
    )
    assert call("control", get, {}, result["ref"])[1]["arrived"] == 1300


def test_pending_read(site: Site) -> None:
    site.open()
    service = dispatch(site)
    service.signer = Mock()
    service.signer.sign.side_effect = TimeoutError
    with pytest.raises(Unavailable):
        service.claim(site.grant("dispatch"), ORIGIN, request(site))
    row = service.store.read(service.key)
    status = service.status(site.grant("control"), ORIGIN, row["ref"])
    assert status["state"] == "PENDING" and status["issued"] is None
    assert service.store.read(service.key) == row


def test_disconnect_between_promise_and_arrival(site: Site, tmp_path: Path) -> None:
    trust = site.shift.trust
    path = tmp_path / "night.sqlite"
    provision(path, trust.active)
    desk = Desk(path, trust.active)
    site.open()
    service = dispatch(site)
    grant = site.grant("dispatch", "team")
    c = request(site)
    promise = service.claim(grant, ORIGIN, c)
    stored = site.db.get_item(TableName="ledger", Key=service.key, ConsistentRead=True)[
        "Item"
    ]
    assert stored["ref"]["S"] == promise["ref"]
    assert stored["ticket"]["S"] == promise["ticket"]
    assert stored["passCode"]["S"] == promise["passCode"]
    site.now += 601
    assert not site.shift.fresh(service.store.read(site.shift.key))
    assert service.claim(grant, ORIGIN, c) == promise
    action = Action("http://localhost:8765", desk.local_token, True)
    assert desk.walk_in(action) == "recorded"
    rescue = Rescue(
        desk, trust.cloud_spki, trust.desk_spki, ReceiptSigner(trust.active, site.desk)
    )
    assert rescue.preview(action, promise["passCode"]).state == "ready"
    result = rescue.confirm(action, promise["passCode"])
    assert result.state == "recorded" and result.receipt
    verify_receipt(
        result.receipt,
        active=trust.active,
        verify_desk=verifier(trust.active, "A1", trust.desk_spki),
        expected_ticket=promise["ticket"],
    )
    with ledger(path, trust.active) as db:
        assert db.execute(
            "SELECT slot,ticket FROM visits ORDER BY slot"
        ).fetchall() == [("R1", promise["ticket"]), ("W1", None)]
        assert db.execute("SELECT token,pending FROM receipts").fetchall() == [
            (result.receipt, 1)
        ]
    # An offline desk must not imply remote confirmation.
    summary = service.status(site.grant("control"), ORIGIN, promise["ref"])
    assert summary["state"] == "ISSUED" and not summary["fresh"]
    assert result.receipt not in json.dumps(summary)


def test_authenticated_return(site: Site) -> None:
    site.open()
    api = dispatch(site)
    c = request(site)
    worker = site.grant("dispatch")
    api.signer = Mock()
    api.signer.sign.side_effect = TimeoutError
    with pytest.raises(Unavailable):
        api.claim(worker, ORIGIN, c)
    ticket = api.store.read(api.key)["ticket"]
    desk = ReceiptSigner(site.shift.trust.active, site.desk)
    code = desk.sign(ticket)
    relay = site.grant("relay")
    with pytest.raises(Conflict):
        api.arrive(relay, ORIGIN, code)
    api = dispatch(site)
    result = api.claim(worker, ORIGIN, c)
    prior = replace(site.shift.m, shift="1" * 12)
    old = ApprovedShift(
        manifest=prior, cloud_digest=prior.digest, desk_digest=prior.digest
    )
    previous = ReceiptSigner(old, site.desk).sign(ticket)
    for invalid in (
        previous,
        code[:-6] + "abcdef",
        desk.sign("0" * 24),
        result["passCode"],
    ):
        with pytest.raises(ValueError):
            api.arrive(relay, ORIGIN, invalid)
    with pytest.raises(PermissionError):
        api.arrive(worker, ORIGIN, code)
    with pytest.raises(LookupError):
        api.arrive(site.grant("relay", "different", "B"), ORIGIN, code)
    with pytest.raises(PermissionError):
        api.arrive(site.grant("delivery", "other"), ORIGIN, code)
    assert api.store.read(api.key)["phase"] == "ISSUED"
    site.now += 350
    tokens = [site.grant("delivery"), relay] * 4
    serialize_provider(site)
    start = Barrier(8, timeout=10)

    def upload(token: str) -> dict[str, object]:
        start.wait()
        return api.arrive(token, ORIGIN, desk.sign(ticket))

    with ThreadPoolExecutor(8) as pool:
        responses = list(pool.map(upload, tokens))
    site.now += 100
    ack = api.arrive(relay, ORIGIN, code)
    assert responses == [ack] * 8
    assert ack["arrivedAt"] == 1350
    assert api.store.read(api.key)["phase"] == "ARRIVED"
    with pytest.raises(ValueError):
        api.arrive(relay, ORIGIN, desk.sign("0" * 24))


def test_reconcile_after_lost_response(site: Site, tmp_path: Path) -> None:
    site.open()
    api = dispatch(site)
    control = site.grant("control")
    phone = site.grant("relay")
    grant = site.grant("delivery")
    trust = site.shift.trust
    path = tmp_path / "shift.db"
    provision(path, trust.active)
    result = api.claim(site.grant("dispatch"), ORIGIN, request(site))
    with pytest.raises(site.db.exceptions.TransactionCanceledException):
        site.shift.close(control, ORIGIN)

    def recover() -> tuple[Desk, str]:
        desk = Desk(path, trust.active)
        rescue = Rescue(
            desk,
            trust.cloud_spki,
            trust.desk_spki,
            ReceiptSigner(trust.active, site.desk),
        )
        receipt = rescue.confirm(
            Action("http://localhost:8765", desk.local_token, True), result["passCode"]
        ).receipt
        assert receipt
        return desk, receipt

    _, original = recover()
    desk, code = recover()
    assert original == code
    initial = api.arrive(phone, ORIGIN, code)
    assert api.arrive(site.grant("relay", "replacement"), ORIGIN, code) == initial

    def deliver(route: str, payload: dict[str, str]) -> tuple[int, object]:
        reply = handle(
            api,
            {
                "headers": {"authorization": "Bearer " + grant, "origin": ORIGIN},
                "routeKey": "POST /" + route,
                "body": json.dumps(payload),
            },
        )
        return int(str(reply["statusCode"])), json.loads(str(reply["body"]))

    box = Outbox(desk, deliver)
    assert box.state()["delivery"] == "pending"
    with pytest.raises(site.db.exceptions.TransactionCanceledException):
        site.shift.close(control, ORIGIN)
    box.tick()
    assert box.state()["arrivedAt"] == initial["arrivedAt"]
    box.tick()
    assert box.state()["synced"]
    site.shift.close(control, ORIGIN)
    with pytest.raises(site.db.exceptions.TransactionCanceledException):
        site.shift.close(control, ORIGIN)


def test_browser_roles(site: Site) -> None:
    site.open()
    service = dispatch(site)

    def call(
        role: str, route: str, data: dict[str, str], team: str = "A"
    ) -> tuple[object, Any]:
        result = handle(
            service,
            {
                "routeKey": "POST /" + route,
                "headers": {
                    "origin": ORIGIN,
                    "authorization": "Bearer " + site.grant(role, team=team),
                },
                "body": json.dumps(data),
            },
        )
        return result["statusCode"], json.loads(str(result["body"]))

    assert call("dispatch", "session", {"role": "relay"})[0] == 403
    assert call("relay", "timeline", {})[0] == 403
    assert call("control", "timeline", {}) == (200, [])
    scoped = call("dispatch", "session", {"role": "dispatch"})
    assert scoped[0] == 200 and scoped == call(
        "dispatch", "session", {"role": "dispatch"}
    )
    assert scoped != call("dispatch", "session", {"role": "dispatch"}, "B")
    c = request(site)
    result = service.claim(site.grant("dispatch"), ORIGIN, c)
    assert call("relay", "team-pass", {}) == (200, result)
    assert call("relay", "team-pass", {}, "B")[0] == 404
    assert call("control", "team-pass", {})[0] == 403
    rows = call("control", "timeline", {})[1]
    assert rows[0]["ref"] == result["ref"] and result["passCode"] not in str(rows)


def test_phone_manual_background_convergence(site: Site, tmp_path: Path) -> None:
    site.open()
    service = dispatch(site)
    result = service.claim(site.grant("dispatch"), ORIGIN, request(site))
    trust = site.shift.trust
    file = tmp_path / "shift.db"
    provision(file, trust.active)
    desk = Desk(file, trust.active)
    action = Action("http://localhost:8765", desk.local_token, True)
    rescue = Rescue(
        desk, trust.cloud_spki, trust.desk_spki, ReceiptSigner(trust.active, site.desk)
    )
    code = rescue.confirm(action, result["passCode"]).receipt
    assert code
    delivery = site.grant("delivery")
    phone = site.grant("relay")
    serialize_provider(site)
    waiting = Event()
    release = Event()
    both = Barrier(2, timeout=8)

    def send(path: str, data: dict[str, str]) -> tuple[int, object]:
        if path == "reconcile":
            return 200, service.reconcile(
                delivery, ORIGIN, data["ticket"], data["digest"], int(data["arrivedAt"])
            )
        if not waiting.is_set():
            waiting.set()
            assert release.wait(12)
        else:
            both.wait()
        return 200, service.arrive(delivery, ORIGIN, data["receipt"])

    box = Outbox(desk, send)
    with ThreadPoolExecutor(2) as pool:
        background = pool.submit(box.tick)
        try:
            assert waiting.wait(5)
            assert desk.walk_in(action) == "recorded"
            manual = pool.submit(box.retry, action)
            both.wait()
            ack = service.arrive(phone, ORIGIN, code)
            assert manual.result(timeout=10)["arrivedAt"] == ack["arrivedAt"]
            site.now += 20
        finally:
            release.set()
        background.result()
    box.tick()
    state = box.state()
    assert state["synced"] and state["delivery"] == "confirmed"
    assert state["arrivedAt"] == ack["arrivedAt"] == 1000
    assert service.store.read(service.key)["arrivedAt"] == "1000"
    with ledger(file, trust.active) as db:
        assert db.execute("SELECT pending FROM receipts").fetchall() == [(0,)]


@pytest.mark.parametrize("trial", range(1, 11))
def test_atomic_evidence(site: Site, trial: int, tmp_path: Path) -> None:
    """Run all three boundaries against the same fresh shift."""
    site.open()
    api = dispatch(site)
    grants = [site.grant("dispatch", f"worker-{i}") for i in range(32)]
    deliveries = [site.grant("delivery"), site.grant("relay")] * 4
    serialize_provider(site)
    launch = Barrier(32, timeout=20)

    def reserve(token: str) -> tuple[str, str]:
        launch.wait()
        try:
            return "issued", api.claim(token, ORIGIN, request(site))["passCode"]
        except Conflict:
            return "conflict", ""
        except Unavailable:
            return "unavailable", ""

    with ThreadPoolExecutor(32) as pool:
        attempts = list(pool.map(reserve, grants))
    counts = Counter(k for k, _ in attempts)
    assert counts == {"issued": 1, "conflict": 31}
    (winner,) = [i for i, (k, _) in enumerate(attempts) if k == "issued"]
    rows = site.db.scan(TableName="ledger", ConsistentRead=True)["Items"]
    (mapping,) = [r for r in rows if r["pk"]["S"].startswith("ACTOR#")]
    (slot,) = [r for r in rows if r["sk"]["S"] == "R1"]
    assert (
        mapping["ticket"] == slot["ticket"] and slot["owner"]["S"] == f"worker-{winner}"
    )
    code = attempts[winner][1]
    assert code == slot["passCode"]["S"]
    trust = site.shift.trust
    path = tmp_path / "desk.db"
    provision(path, trust.active)
    desk = Desk(path, trust.active)
    action = Action("http://localhost:8765", desk.local_token, True)
    rescue = Rescue(
        desk, trust.cloud_spki, trust.desk_spki, ReceiptSigner(trust.active, site.desk)
    )
    admit = Barrier(16, timeout=20)

    def confirm(_: int) -> tuple[str, str | None]:
        admit.wait()
        result = rescue.confirm(action, code)
        return result.state, result.receipt

    with ThreadPoolExecutor(16) as pool:
        visits = list(pool.map(confirm, range(16)))
    admissions = Counter(k for k, _ in visits)
    assert admissions == {"recorded": 1, "existing": 15}
    (receipt,) = {v for _, v in visits}
    assert receipt
    upload = Barrier(8, timeout=20)

    def submit(token: str) -> dict[str, object]:
        upload.wait()
        return api.arrive(token, ORIGIN, receipt)

    with ThreadPoolExecutor(8) as pool:
        responses = list(pool.map(submit, deliveries))
    assert responses == [responses[0]] * 8
    with ledger(path, trust.active) as db:
        assert db.execute("SELECT slot,ticket FROM visits").fetchall() == [
            ("R1", slot["ticket"]["S"])
        ]
        assert db.execute("SELECT pending,token FROM receipts").fetchall() == [
            (1, receipt)
        ]
    final = api.store.read(api.key)
    assert (
        final["phase"] == "ARRIVED"
        and int(final["arrivedAt"]) == responses[0]["arrivedAt"]
    )
    print(
        f"trial={trial} winner={winner} issued={counts['issued']} conflicts={counts['conflict']} errors={counts['unavailable']} new={admissions['recorded']} existing={admissions['existing']} acknowledgements={len(responses)} final={final['phase']}"
    )


def test_lambda_handoff(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    import time

    from ember_cloud import runtime

    site.now = int(time.time())
    domain = "example123.execute-api.ap-south-1.amazonaws.com"
    sdk = Mock()
    kms = Mock()

    def sign(**kw: Any) -> dict[str, object]:
        assert kw["KeyId"] == "pinned"
        return dict(
            Signature=site.cloud.sign(kw["Message"], ec.ECDSA(hashes.SHA256())),
            SigningAlgorithm="ECDSA_SHA_256",
        )

    kms.sign.side_effect = sign
    sdk.client.side_effect = {"kms": kms, "dynamodb": site.db}.__getitem__
    monkeypatch.setattr(runtime, "import_module", lambda _: sdk)
    monkeypatch.setenv("EMBER_TABLE", "ledger")
    monkeypatch.setenv("EMBER_KEY", "pinned")
    monkeypatch.setenv("AWS_REGION", "ap-south-1")

    def post(
        mode: str, path: str, token: str, status: int = 200, /, **data: str
    ) -> Any:
        monkeypatch.setenv("EMBER_MODE", mode)
        r = runtime.handler(
            {
                "routeKey": "POST /" + path,
                "requestContext": {"domainName": domain, "apiId": "example123"},
                "headers": {
                    "origin": "https://" + domain,
                    "authorization": "Bearer " + token,
                },
                "body": json.dumps(data),
            },
            None,
        )
        assert r["statusCode"] == status
        return json.loads(str(r["body"]))

    m = site.shift.m
    desk = site.grant("desk")
    post("Receipt", "ready", desk, digest=m.digest)
    post("Receipt", "ready", desk, 403, digest=m.digest)
    staff = site.grant("dispatch")
    post("Reader", "session", staff, role="dispatch")
    data = dict(site=m.site, shift=m.shift, slot="R1", requestId=str(uuid4()))
    post("Reader", "claims", staff, 404, **data)
    post("Signer", "claims", site.grant("relay"), 403, **data)
    assert not kms.sign.called
    claim = post("Signer", "claims", staff, **data)
    assert post("Signer", "claims", staff, **data) == claim
    assert kms.sign.call_count == 1
    relay = site.grant("relay")
    assert post("Reader", "team-pass", relay) == claim
    receipt = ReceiptSigner(site.shift.trust.active, site.desk).sign(claim["ticket"])
    ack = post("Receipt", "receipts", relay, receipt=receipt)
    delivery = site.grant("delivery")
    assert post("Receipt", "receipts", delivery, receipt=receipt) == ack
    post(
        "Receipt",
        "reconcile",
        delivery,
        ticket=claim["ticket"],
        digest=m.digest,
        arrivedAt=str(ack["arrivedAt"]),
    )
    control = site.grant("control")
    assert post("Reader", "timeline", control)[0]["state"] == "ARRIVED"
    post("Receipt", "close", control, digest=m.digest)
