"""Same receipt contract at a laptop terminal and an AWS Lambda URL."""

import base64
import json
import os
import time
from collections.abc import Callable
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import import_module
from pathlib import Path
from pkgutil import get_data
from typing import Any

from .packet import Frame, decode
from .storage import Collision, accept, cloud_accept

type Commit = Callable[[Frame], tuple[bool, int]]


def ingest(raw: bytes, public: bytes, commit: Commit) -> tuple[int, dict[str, object]]:
    if len(raw) > 512:
        return 413, {"state": "oversize"}
    try:
        frame = decode(raw.decode("ascii"), public)
    except ValueError:
        return 400, {"state": "rejected"}
    try:
        new, when = commit(frame)
    except Collision:
        return 409, {"state": "conflict"}
    except Exception:
        return 503, {"state": "retry"}
    return (201 if new else 200), dict(
        frame.report(), state="stored" if new else "duplicate", received=when
    )


def handle(
    method: str, path: str, raw: bytes, public: bytes, commit: Commit
) -> dict[str, Any]:
    kind = "application/json"
    if method == "GET" and path == "/":
        kind = "text/html; charset=utf-8"
        page = get_data("relay", "courier.html")
        if not page:
            raise RuntimeError("Missing courier")
        status, body = 200, page.decode()
    elif method == "POST" and path == "/frames":
        status, result = ingest(raw, public, commit)
        body = json.dumps(result, separators=(",", ":"))
    else:
        status, body = 404, '{"state":"unknown"}'
    return {
        "statusCode": status,
        "body": body,
        "headers": {
            "content-type": kind,
            "cache-control": "no-store",
            "referrer-policy": "no-referrer",
            "x-content-type-options": "nosniff",
            "content-security-policy": "default-src 'none'; base-uri 'none'; frame-ancestors 'none'; connect-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'",
        },
    }


def handler(event: dict[str, Any], context: object) -> dict[str, Any]:
    method = event["requestContext"]["http"]["method"]

    def store(frame: Frame) -> tuple[bool, int]:
        table = (
            import_module("boto3").resource("dynamodb").Table(os.environ["FRAME_TABLE"])
        )
        return cloud_accept(table, frame)

    return handle(
        method,
        event["rawPath"],
        b"" if event.get("isBase64Encoded") else (event.get("body") or "").encode(),
        base64.b64decode(os.environ["NODE_PUBLIC"], validate=True),
        store,
    )


def serve(bind: str, port: int, db: Path, public: bytes) -> None:
    class Endpoint(BaseHTTPRequestHandler):
        timeout = 8

        def log_message(self, format: str, *args: object) -> None:
            pass

        def do_GET(self) -> None:
            self.respond(b"")

        def do_POST(self) -> None:
            length = self.headers.get("Content-Length", "")
            if not length.isdecimal() or len(length) > 3 or int(length) > 512:
                self.send_error(413)
                return
            self.respond(self.rfile.read(int(length)))

        def respond(self, raw: bytes) -> None:
            res = handle(self.command, self.path, raw, public, partial(accept, db))
            data = res["body"].encode()
            self.send_response(res["statusCode"])
            for k, v in res["headers"].items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            if self.command == "POST":
                row = json.loads(data)
                print(
                    time.strftime("%H:%M:%S"),
                    row["state"].upper(),
                    row.get("ref", ""),
                    flush=True,
                )
                if "samples" in row:
                    print(
                        f"  node {row['node']}   seq {row['seq']}   {row['bytes']} bytes   signature OK"
                    )
                    print("  ms       SoC       CPU")
                    for ms, temp, cpu in row["samples"]:
                        print(
                            f"  {ms:5}   {temp / 100:6.2f} C   {cpu:3}%  "
                            + "|" * (cpu // 4),
                            flush=True,
                        )
            self.wfile.write(data)

    with ThreadingHTTPServer((bind, port), Endpoint) as server:
        print(
            f"EMBER  /  receiver listening on http://{bind}:{port}   Ctrl+C to stop",
            flush=True,
        )
        server.serve_forever()
