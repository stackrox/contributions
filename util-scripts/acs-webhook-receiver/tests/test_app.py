import io
import json

from fastapi.testclient import TestClient

from webhook_core.app import MAX_BODY_BYTES, create_webhook_app
from webhook_core.auth import AuthConfig
from webhook_core.handler import CompositeHandler, StdoutStreamHandler


class RecordingHandler:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def on_alert(self, alert, extras, request_meta) -> None:
        self.calls.append((alert, extras, request_meta))


class RaisingHandler:
    def on_alert(self, alert, extras, request_meta) -> None:
        raise RuntimeError("boom")


def test_healthz():
    client = TestClient(create_webhook_app(RecordingHandler()))
    assert client.get("/healthz").status_code == 200


def test_openapi_disabled():
    client = TestClient(create_webhook_app(RecordingHandler()))
    assert client.get("/openapi.json").status_code == 404


def test_webhook_ok_and_handler():
    handler = RecordingHandler()
    client = TestClient(create_webhook_app(handler))
    body = {"alert": {"id": "t", "policy": {"name": "x"}}, "source": "rhacs"}
    resp = client.post("/webhook", json=body)
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}
    assert len(handler.calls) == 1
    alert, extras, _meta = handler.calls[0]
    assert alert["id"] == "t"
    assert extras == {"source": "rhacs"}


def test_webhook_missing_alert_400():
    client = TestClient(create_webhook_app(RecordingHandler()))
    resp = client.post("/webhook", json={"source": "rhacs"})
    assert resp.status_code == 400


def test_webhook_bearer_401():
    client = TestClient(
        create_webhook_app(RecordingHandler(), AuthConfig(bearer_token="secret"))
    )
    resp = client.post("/webhook", json={"alert": {"id": "t"}})
    assert resp.status_code == 401
    resp = client.post(
        "/webhook",
        json={"alert": {"id": "t"}},
        headers={"Authorization": "Bearer secret"},
    )
    assert resp.status_code == 200


def test_handler_error_still_200():
    client = TestClient(create_webhook_app(RaisingHandler()))
    resp = client.post("/webhook", json={"alert": {"id": "t"}})
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}


def test_stdout_stream_ndjson():
    buf = io.StringIO()
    handler = StdoutStreamHandler(stream=buf, write_stdout=True)
    client = TestClient(create_webhook_app(handler))
    client.post("/webhook", json={"alert": {"id": "t"}, "source": "rhacs"})
    line = buf.getvalue().strip()
    record = json.loads(line)
    assert record["alert"]["id"] == "t"
    assert record["extras"] == {"source": "rhacs"}
    assert "received_at" in record


def test_composite_continues_after_failure():
    second = RecordingHandler()
    client = TestClient(
        create_webhook_app(CompositeHandler([RaisingHandler(), second]))
    )
    resp = client.post("/webhook", json={"alert": {"id": "t"}})
    assert resp.status_code == 200
    assert len(second.calls) == 1


def test_body_too_large_413():
    client = TestClient(create_webhook_app(RecordingHandler()))
    huge = b'{"alert":{"id":"' + (b"x" * (MAX_BODY_BYTES + 10)) + b'"}}'
    resp = client.post(
        "/webhook",
        content=huge,
        headers={"Content-Type": "application/json"},
    )
    assert resp.status_code == 413
