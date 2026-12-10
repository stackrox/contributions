"""FastAPI factory for ACS Generic Webhook alert intake."""

from __future__ import annotations

import json
import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .auth import AuthConfig
from .handler import AlertHandler
from .parse import ParseError, parse_alert_envelope

log = logging.getLogger("webhook_core")

# Cap JSON body size (public tunnels make unbounded uploads easy).
MAX_BODY_BYTES = 1_048_576  # 1 MiB


def create_webhook_app(handler: AlertHandler, auth: AuthConfig | None = None) -> FastAPI:
    """
    Build a FastAPI app that accepts ACS Generic Webhook alert POSTs.

    ``POST /webhook`` requires a JSON object with an ``alert`` key.
    After successful parse/auth, always returns HTTP 200 even if ``on_alert``
    raises (failures are logged). Central treats non-2xx as notifier errors.
    """
    auth_config = auth or AuthConfig()
    app = FastAPI(
        title="ACS webhook receiver",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/webhook")
    async def webhook(request: Request) -> JSONResponse:
        auth_config.check_request(request)

        content_length = request.headers.get("content-length")
        if content_length is not None:
            try:
                declared = int(content_length)
            except ValueError:
                return JSONResponse(
                    {"ok": False, "error": "invalid Content-Length"},
                    status_code=400,
                )
            if declared > MAX_BODY_BYTES:
                return JSONResponse(
                    {"ok": False, "error": "body too large"},
                    status_code=413,
                )

        raw = await request.body()
        if len(raw) > MAX_BODY_BYTES:
            return JSONResponse(
                {"ok": False, "error": "body too large"},
                status_code=413,
            )
        try:
            body: Any = json.loads(raw)
        except Exception:
            return JSONResponse({"ok": False, "error": "invalid JSON"}, status_code=400)
        try:
            alert, extras = parse_alert_envelope(body)
        except ParseError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)

        request_meta = {
            "client": request.client.host if request.client else None,
            "user_agent": request.headers.get("user-agent"),
        }
        try:
            handler.on_alert(alert, extras, request_meta)
        except Exception:
            log.exception("on_alert failed")
        return JSONResponse({"ok": True}, status_code=200)

    return app
