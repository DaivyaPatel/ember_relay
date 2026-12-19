"""Start a single offline caretaker desk from trusted local files."""

import argparse
import getpass
import json
import sqlite3
import sys
from dataclasses import asdict
from importlib.resources import files
from pathlib import Path

import uvicorn
from ember_protocol import ApprovedShift, Manifest
from ember_protocol.trust import TrustedKeys
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from starlette.concurrency import run_in_threadpool

from .admission import Action, Desk
from .ledger import provision
from .provision import DeskSession
from .rescue import Rescue


def create_app(rescue: Rescue) -> FastAPI:
    app = FastAPI(
        openapi_url=None, docs_url=None, redoc_url=None, redirect_slashes=False
    )
    desk = rescue.desk
    headers = {
        "Cache-Control": "no-store",
        "Referrer-Policy": "no-referrer",
        "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
    }

    def home() -> HTMLResponse:
        return HTMLResponse(
            files("ember_desk").joinpath("desk.html").read_text(encoding="utf8"),
            headers=headers,
        )

    def script() -> HTMLResponse:
        return HTMLResponse(
            files("ember_desk").joinpath("desk.js").read_text(encoding="utf8"),
            media_type="text/javascript",
            headers=headers,
        )

    def perform(action: Action, operation: str, code: str) -> dict[str, object]:
        if operation == "availability":
            return {"walk_in_available": desk.walk_in_available(action)}
        if operation == "walk-in":
            return {"state": desk.walk_in(action)}
        if operation == "preview":
            return asdict(rescue.preview(action, code))
        if operation == "confirm":
            return asdict(rescue.confirm(action, code))
        raise PermissionError

    async def submit(operation: str, request: Request) -> JSONResponse:
        try:
            h = request.headers
            if (
                h.get("host") != "localhost:8765"
                or h.get("content-type") != "application/json"
                or not h.get("authorization", "").startswith("Bearer ")
            ):
                raise PermissionError
            data = bytearray()
            async for part in request.stream():
                if len(data) + len(part) > 4096:
                    raise ValueError
                data.extend(part)
            body = json.loads(data)
            if not isinstance(body, dict) or not isinstance(body.get("code", ""), str):
                raise ValueError
            action = Action(
                h.get("origin", ""),
                h["authorization"][7:],
                body.get("confirm") == operation,
            )
            result = await run_in_threadpool(
                perform, action, operation, body.get("code", "")
            )
            return JSONResponse(result, headers=headers)
        except PermissionError:
            return JSONResponse({"state": "session_required"}, 403, headers=headers)
        except (ValueError, RecursionError):
            return JSONResponse({"state": "review"}, 400, headers=headers)
        except (sqlite3.Error, RuntimeError, OSError):
            return JSONResponse({"state": "check_desk"}, 503, headers=headers)

    app.add_api_route("/", home, methods=["GET"])
    app.add_api_route("/desk.js", script, methods=["GET"])
    app.add_api_route("/desk/{operation}", submit, methods=["POST"])
    return app


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["init", "serve"])
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        parser.error("Use a private interactive terminal")
    root: Path = args.directory
    manifest = Manifest.from_json((root / "manifest.json").read_bytes())
    active = ApprovedShift(
        manifest=manifest,
        cloud_digest=input("Dispatch digest: ").strip(),
        desk_digest=input("Desk digest: ").strip(),
    )
    trust = TrustedKeys(
        active=active,
        cloud_spki=(root / "cloud.der").read_bytes(),
        desk_spki=(root / "desk.der").read_bytes(),
        confirmed_cloud=input("Dispatch fingerprint: ").strip(),
        confirmed_desk=input("Desk fingerprint: ").strip(),
    )
    signer = DeskSession(
        root / "keys", getpass.getpass("Key passphrase: ").encode(), trust
    )
    path = root / "shift.sqlite"
    if args.mode == "init":
        provision(path, active)
        return
    desk = Desk(path, active)
    app = create_app(Rescue(desk, trust.cloud_spki, trust.desk_spki, signer))
    print("Caretaker session (15 minutes):", desk.local_token)
    uvicorn.run(app, host="127.0.0.1", port=8765, access_log=False, proxy_headers=False)


if __name__ == "__main__":
    main()
