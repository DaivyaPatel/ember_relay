"""Lambda boundary for a single operator-enrolled DEMO7 shift."""

import base64
import os
from importlib import import_module
from pathlib import Path
from typing import Any

from ember_protocol import ApprovedShift, Manifest
from ember_protocol.trust import TrustedKeys

from .access import Sessions, Store, fields, session_key
from .api import handle
from .claims import Dispatch
from .shift import Shift
from .signing import KmsClient, PassSigner

ROUTES = {
    "Signer": ("POST /claims",),
    "Receipt": ("POST /receipts", "POST /reconcile", "POST /ready", "POST /close"),
    "Reader": ("POST /session", "POST /team-pass", "POST /timeline"),
    "Staff": ("GET /", "GET /shift.js"),
}


def service(store: Store, kms: KmsClient, key_id: str, origin: str) -> Dispatch:
    row = store.read(fields(pk="SITE#DEMO7", sk="ACTIVE"))
    manifest = Manifest.from_json(row["manifest"].encode())
    active = ApprovedShift(
        manifest=manifest,
        cloud_digest=row["digest"],
        desk_digest=row["approvedDeskDigest"],
    )
    trust = TrustedKeys(
        active=active,
        cloud_spki=base64.b64decode(row["cloudPublic"], validate=True),
        desk_spki=base64.b64decode(row["deskPublic"], validate=True),
        confirmed_cloud=manifest.cloud_fingerprint,
        confirmed_desk=row["deskKey"],
    )
    if manifest.site != "DEMO7" or manifest.shift != row["shiftId"]:
        raise ValueError("Inconsistent shift")
    shift = Shift(Sessions(store, origin, manifest.digest), trust, row["deskId"])
    return Dispatch(shift, PassSigner(active, kms, key_id, trust.cloud_spki))


def response(
    status: int, body: str, kind: str = "application/json"
) -> dict[str, object]:
    return {
        "statusCode": status,
        "headers": {
            "content-type": kind,
            "cache-control": "no-store",
            "referrer-policy": "no-referrer",
            "x-content-type-options": "nosniff",
            "content-security-policy": "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; style-src 'unsafe-inline'; img-src data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        },
        "body": body,
    }


def handler(event: dict[str, object], context: object) -> dict[str, object]:
    route = event.get("routeKey")
    mode = os.environ["EMBER_MODE"]
    if route not in ROUTES[mode]:
        return response(404, '"unknown"')
    try:
        if mode == "Staff":
            name = "shift.js" if route == "GET /shift.js" else "index.html"
            asset = Path(__file__).parent.parent / "staff" / name
            return response(
                200,
                asset.read_text(encoding="utf8"),
                "text/javascript; charset=utf-8"
                if name == "shift.js"
                else "text/html; charset=utf-8",
            )
        headers = event.get("headers")
        # Use the gateway-generated context, never a client-supplied Host.
        request = event.get("requestContext")
        if not isinstance(request, dict) or not request.get("apiId"):
            raise PermissionError
        domain = (
            f"{request['apiId']}.execute-api.{os.environ['AWS_REGION']}.amazonaws.com"
        )
        if request.get("domainName") != domain:
            raise PermissionError
        origin = "https://" + domain
        if not isinstance(headers, dict) or headers.get("origin") != origin:
            raise PermissionError
        auth = headers.get("authorization")
        if not isinstance(auth, str) or not auth.startswith("Bearer "):
            raise PermissionError
        session_key(auth[7:])
        sdk: Any = import_module("boto3")
        store = Store(sdk.client("dynamodb"), os.environ["EMBER_TABLE"])
        app = service(store, sdk.client("kms"), os.environ["EMBER_KEY"], origin)
        return handle(app, event)
    except PermissionError:
        return response(403, '"forbidden"')
    except Exception:
        print('{"category":"service_unavailable","status":503}')
        return response(503, '"unavailable"')
