"""Liveness probe for the IAM-protected HTTP API."""

import json


def _probe(event: object) -> dict[str, object]:
    """Reject calls that did not pass through the expected API route."""
    if not isinstance(event, dict) or event.get("routeKey") != "GET /health":
        return {"statusCode": 404, "body": "Unknown route"}
    return {"statusCode": 200, "body": "ember-relay:ok"}


def health(event: object, context: object) -> dict[str, object]:
    """Log only fixed categories, never event fields or exception details."""
    try:
        response = _probe(event)
    except Exception:
        print(json.dumps({"category": "internal_error", "status": 500}))
        return {"statusCode": 500, "body": "Internal error"}
    if response["statusCode"] == 404:
        print(json.dumps({"category": "unknown_route", "status": 404}))
    return response
