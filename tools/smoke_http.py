"""Check the Mumbai HTTP API with and without a signed request."""

import argparse
import re
from collections.abc import Callable
from contextlib import closing
from http.client import HTTPException, HTTPSConnection

from tools.aws_check import REGION

PATH = "/demo/health"
Get = Callable[[str, bool], tuple[int, bytes]]


def get(host: str, signed: bool) -> tuple[int, bytes]:
    headers: dict[str, str] = {}
    if signed:
        from botocore.auth import SigV4Auth
        from botocore.awsrequest import AWSRequest
        from botocore.exceptions import BotoCoreError, ClientError
        from botocore.session import Session

        try:
            session = Session(profile="ember-relay")
            credentials = session.get_credentials()
            if credentials is None:
                raise RuntimeError("Sign in with the project profile")
            request = AWSRequest(method="GET", url=f"https://{host}{PATH}")
            SigV4Auth(
                credentials.get_frozen_credentials(), "execute-api", REGION
            ).add_auth(request)
        except (BotoCoreError, ClientError):
            raise RuntimeError(
                "Check the ember-relay profile and renew the AWS session"
            ) from None
        headers = dict(request.headers.items())
    with closing(HTTPSConnection(host, timeout=10)) as connection:
        connection.request("GET", PATH, headers=headers)
        response = connection.getresponse()
        return response.status, response.read(128)


def verify(api_id: str, fetch: Get = get) -> None:
    if not re.fullmatch("[a-z0-9]{10}", api_id):
        raise ValueError("Expected a ten-character HTTP API ID")
    host = f"{api_id}.execute-api.{REGION}.amazonaws.com"
    unsigned, _ = fetch(host, False)
    if unsigned != 403:
        raise RuntimeError(f"Expected unsigned HTTP 403, received {unsigned}")
    status, body = fetch(host, True)
    if status != 200 or body != b"ember-relay:ok":
        raise RuntimeError(f"Unexpected signed response (HTTP {status})")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-id", required=True)
    args = parser.parse_args()
    try:
        verify(args.api_id)
    except (HTTPException, OSError, RuntimeError, ValueError) as error:
        print(f"Smoke check failed: {error}")
        return 1
    print("Unsigned HTTP 403, signed HTTP 200 with expected body")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
