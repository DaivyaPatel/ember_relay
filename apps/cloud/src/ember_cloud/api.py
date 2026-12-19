"""HTTP API payload v2 adapter for an already enrolled deployment."""

import hashlib
import json

from .claims import Claim, Conflict, Dispatch, SigningPending


def handle(service: Dispatch, event: dict[str, object]) -> dict[str, object]:
    def reply(status: int, data: object) -> dict[str, object]:
        return {
            "statusCode": status,
            "headers": {
                "content-type": "application/json",
                "cache-control": "no-store",
            },
            "body": json.dumps(data, separators=(",", ":")),
        }

    headers = event.get("headers")
    if not isinstance(headers, dict):
        return reply(403, "forbidden")
    auth = headers.get("authorization")
    origin = headers.get("origin")
    if (
        not isinstance(auth, str)
        or not auth.startswith("Bearer ")
        or origin != service.shift.sessions.origin
    ):
        return reply(403, "forbidden")
    token = auth[7:]
    route = event.get("routeKey")
    try:
        if route in ("GET /claims/{ticket}", "GET /passes/{ticket}"):
            params = event.get("pathParameters")
            if not isinstance(params, dict) or not isinstance(
                params.get("ticket"), str
            ):
                return reply(400, "invalid")
            if route == "GET /claims/{ticket}":
                return reply(200, service.status(token, origin, params["ticket"]))
            return reply(200, service.retrieve(token, origin, params["ticket"]))
        raw = event.get("body", "{}")
        if not isinstance(raw, str) or len(raw) > 2048 or event.get("isBase64Encoded"):
            return reply(400, "invalid")
        data = json.loads(raw)
        if not isinstance(data, dict) or not all(
            isinstance(v, str) for v in data.values()
        ):
            return reply(400, "invalid")
        if route == "POST /claims" and set(data) == {
            "site",
            "shift",
            "slot",
            "requestId",
        }:
            claim = Claim(data["requestId"], data["site"], data["shift"], data["slot"])
            return reply(200, service.claim(token, origin, claim))
        if route == "POST /ready" and set(data) == {"digest"}:
            service.shift.ready(token, origin, data["digest"])
            return reply(200, "ready")
        if route == "POST /receipts" and set(data) == {"receipt"}:
            return reply(200, service.arrive(token, origin, data["receipt"]))
        if route == "POST /session" and set(data) == {"role"}:
            op = {"dispatch": "claim", "relay": "pass", "control": "close"}.get(
                data["role"]
            )
            if not op:
                raise PermissionError
            actor = service.shift.sessions.authorize(token, origin, op)
            if actor.role != data["role"]:
                raise PermissionError
            m = service.shift.m
            scope = hashlib.sha256(
                f"{m.digest}/{actor.actor}/{actor.team}".encode()
            ).hexdigest()
            return reply(
                200, dict(site=m.site, shift=m.shift, team=actor.team, scope=scope)
            )
        if route == "POST /team-pass" and not data:
            service.shift.sessions.authorize(token, origin, "pass")
            row = service.store.read(service.key)
            return reply(200, service.retrieve(token, origin, row["ticket"]))
        if route == "POST /timeline" and not data:
            service.shift.sessions.authorize(token, origin, "close")
            row = service.store.read(service.key)
            return reply(
                200, [service.status(token, origin, row["ref"])] if row else []
            )
        if route == "POST /reconcile" and set(data) == {
            "ticket",
            "digest",
            "arrivedAt",
        }:
            return reply(
                200,
                service.reconcile(
                    token,
                    origin,
                    data["ticket"],
                    data["digest"],
                    int(data["arrivedAt"]),
                ),
            )
        if route == "POST /close" and data == {"digest": service.shift.m.digest}:
            service.shift.close(token, origin)
            return reply(200, "closed")
        return reply(400, "invalid")
    except PermissionError:
        return reply(403, "forbidden")
    except LookupError:
        return reply(404, "unknown")
    except Conflict:
        return reply(409, "conflict")
    except SigningPending:
        return reply(503, "signing_pending")
    except (ValueError, RecursionError):
        return reply(400, "invalid")
    except Exception:
        return reply(503, "retry_same_request")
