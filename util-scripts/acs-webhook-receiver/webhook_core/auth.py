"""HTTP auth for ACS Generic Webhook receivers."""

from __future__ import annotations

import base64
import hmac
import secrets
from dataclasses import dataclass

from fastapi import HTTPException, Request, status


@dataclass(frozen=True)
class AuthConfig:
    """Basic and/or Bearer checks. If both unset, auth is disabled (library only).

    The CLI refuses to listen with auth disabled unless ``--allow-insecure``.
    """

    bearer_token: str | None = None
    username: str | None = None
    password: str | None = None

    def __post_init__(self) -> None:
        user = self.username or ""
        password = self.password or ""
        if bool(user) != bool(password):
            raise ValueError("username and password must both be set or both be empty")

    @property
    def enabled(self) -> bool:
        return bool(self.bearer_token) or bool(self.username)

    def check_request(self, request: Request) -> None:
        if not self.enabled:
            return
        authorization = request.headers.get("Authorization")
        if self.bearer_token and _bearer_ok(authorization, self.bearer_token):
            return
        if self.username and _basic_ok(authorization, self.username, self.password or ""):
            return
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="unauthorized",
            headers={"WWW-Authenticate": _www_authenticate(self)},
        )


def _www_authenticate(cfg: AuthConfig) -> str:
    if cfg.username:
        return 'Basic realm="acs-webhook"'
    return "Bearer"


def _digest_eq(left: str | bytes, right: str | bytes) -> bool:
    """Constant-time equality; never raises on length mismatch."""
    try:
        return secrets.compare_digest(left, right)
    except (TypeError, ValueError):
        return False


def _bearer_ok(authorization: str | None, expected: str) -> bool:
    if not authorization:
        return False
    scheme, _, value = authorization.partition(" ")
    if scheme.lower() != "bearer" or not value:
        return False
    return _digest_eq(value.encode("utf-8"), expected.encode("utf-8"))


def _basic_ok(authorization: str | None, username: str, password: str) -> bool:
    if not authorization:
        return False
    scheme, _, value = authorization.partition(" ")
    if scheme.lower() != "basic" or not value:
        return False
    try:
        decoded = base64.b64decode(value, validate=True).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return False
    user, sep, pwd = decoded.partition(":")
    if sep != ":":
        return False
    return _digest_eq(user, username) and _digest_eq(pwd, password)
