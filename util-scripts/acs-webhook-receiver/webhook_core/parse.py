"""Parse ACS Generic Webhook alert envelopes."""

from __future__ import annotations

from typing import Any


class ParseError(ValueError):
    """Raised when the webhook body is not a valid alert envelope."""


def parse_alert_envelope(body: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """
    Split a webhook JSON body into (alert, extras).

    Expects a JSON object with an ``alert`` object. All other top-level keys
    are returned as ``extras`` (ACS Extra fields on the notifier).
    """
    if not isinstance(body, dict):
        raise ParseError("body must be a JSON object")
    alert = body.get("alert")
    if not isinstance(alert, dict):
        raise ParseError('body must contain an "alert" object')
    extras = {k: v for k, v in body.items() if k != "alert"}
    return alert, extras
