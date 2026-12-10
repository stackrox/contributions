import base64

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from webhook_core.auth import AuthConfig


def _request(authorization: str | None = None) -> Request:
    headers = []
    if authorization is not None:
        headers.append((b"authorization", authorization.encode("latin-1")))
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/webhook",
        "raw_path": b"/webhook",
        "query_string": b"",
        "headers": headers,
        "client": ("127.0.0.1", 12345),
        "server": ("test", 80),
    }
    return Request(scope)


def test_auth_disabled_allows():
    AuthConfig().check_request(_request())


def test_bearer_accepts():
    AuthConfig(bearer_token="secret").check_request(_request("Bearer secret"))


def test_bearer_rejects_wrong():
    with pytest.raises(HTTPException) as exc:
        AuthConfig(bearer_token="secret").check_request(_request("Bearer other"))
    assert exc.value.status_code == 401


def test_basic_accepts():
    token = base64.b64encode(b"user:pass").decode("ascii")
    AuthConfig(username="user", password="pass").check_request(_request(f"Basic {token}"))


def test_basic_rejects_wrong():
    token = base64.b64encode(b"user:nope").decode("ascii")
    with pytest.raises(HTTPException):
        AuthConfig(username="user", password="pass").check_request(_request(f"Basic {token}"))


def test_half_basic_rejected_at_config():
    with pytest.raises(ValueError):
        AuthConfig(username="user", password=None)
