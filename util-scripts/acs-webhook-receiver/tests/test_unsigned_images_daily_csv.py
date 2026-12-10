"""Tests for examples/unsigned_images_daily_csv.py."""

from __future__ import annotations

import base64
import csv
import importlib.util
from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from webhook_core import AuthConfig, create_webhook_app

POLICY = "image not signed"

_EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "unsigned_images_daily_csv.py"


def _load_example():
    spec = importlib.util.spec_from_file_location("unsigned_images_daily_csv", _EXAMPLE)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ex = _load_example()


def _matching_alert(**overrides):
    alert = {
        "id": "alert-1",
        "policy": {"name": POLICY, "severity": "HIGH"},
        "deployment": {
            "name": "payments",
            "namespace": "prod",
            "clusterName": "lab",
        },
        "image": {"name": "quay.io/app/pay:1"},
        "violations": [
            {"message": "image is not signed", "image": "quay.io/app/pay:1"},
        ],
    }
    alert.update(overrides)
    return alert


def test_no_policy_filter_accepts_any_policy(tmp_path: Path):
    handler = ex.UnsignedImagesDailyCsv(tmp_path, policy_name=None)
    handler.on_alert(
        {"id": "x", "policy": {"name": "Something else"}, "violations": [{"message": "m"}]},
        {},
        {},
    )
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    with (tmp_path / f"unsigned-images-{day}.csv").open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 1
    assert rows[0]["policy"] == "Something else"


def test_optional_policy_filter_ignores_other(tmp_path: Path):
    handler = ex.UnsignedImagesDailyCsv(tmp_path, POLICY)
    handler.on_alert(
        {"id": "x", "policy": {"name": "Something else"}},
        {},
        {},
    )
    assert list(tmp_path.glob("unsigned-images-*.csv")) == []


def test_writes_daily_csv_with_header_and_row(tmp_path: Path):
    handler = ex.UnsignedImagesDailyCsv(tmp_path)
    handler.on_alert(_matching_alert(), {}, {})

    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    path = tmp_path / f"unsigned-images-{day}.csv"
    assert path.is_file()

    with path.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 1
    row = rows[0]
    assert row["alert_id"] == "alert-1"
    assert row["policy"] == POLICY
    assert row["severity"] == "HIGH"
    assert row["cluster"] == "lab"
    assert row["namespace"] == "prod"
    assert row["deployment"] == "payments"
    assert row["image"] == "quay.io/app/pay:1"
    assert row["violation"] == "image is not signed"
    assert row["received_at"]


def test_one_row_per_violation(tmp_path: Path):
    handler = ex.UnsignedImagesDailyCsv(tmp_path)
    handler.on_alert(
        _matching_alert(
            violations=[
                {"message": "first", "image": "img:1"},
                {"message": "second", "image": "img:2"},
            ]
        ),
        {},
        {},
    )
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    with (tmp_path / f"unsigned-images-{day}.csv").open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert [r["violation"] for r in rows] == ["first", "second"]
    assert [r["image"] for r in rows] == ["img:1", "img:2"]


def test_empty_violations_still_writes_summary_row(tmp_path: Path):
    handler = ex.UnsignedImagesDailyCsv(tmp_path)
    handler.on_alert(
        _matching_alert(violations=[], image={"name": "quay.io/app/pay:1"}),
        {},
        {},
    )
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    with (tmp_path / f"unsigned-images-{day}.csv").open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 1
    assert rows[0]["image"] == "quay.io/app/pay:1"
    assert rows[0]["violation"] == ""


def test_second_alert_same_day_appends_without_second_header(tmp_path: Path):
    handler = ex.UnsignedImagesDailyCsv(tmp_path)
    handler.on_alert(_matching_alert(id="a1"), {}, {})
    handler.on_alert(_matching_alert(id="a2", violations=[{"message": "again"}]), {}, {})

    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    text = (tmp_path / f"unsigned-images-{day}.csv").read_text(encoding="utf-8")
    assert text.count("received_at,alert_id") == 1
    with (tmp_path / f"unsigned-images-{day}.csv").open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert [r["alert_id"] for r in rows] == ["a1", "a2"]


def test_http_webhook_writes_csv(tmp_path: Path):
    handler = ex.UnsignedImagesDailyCsv(tmp_path)
    app = create_webhook_app(
        handler,
        AuthConfig(username="acs", password="secret"),
    )
    client = TestClient(app)
    token = base64.b64encode(b"acs:secret").decode("ascii")
    resp = client.post(
        "/webhook",
        json={"alert": _matching_alert(), "source": "test"},
        headers={"Authorization": f"Basic {token}"},
    )
    assert resp.status_code == 200
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    assert (tmp_path / f"unsigned-images-{day}.csv").is_file()


def test_http_with_filter_skips_other_policy(tmp_path: Path):
    handler = ex.UnsignedImagesDailyCsv(tmp_path, POLICY)
    client = TestClient(create_webhook_app(handler))
    resp = client.post(
        "/webhook",
        json={"alert": {"id": "z", "policy": {"name": "Other"}}},
    )
    assert resp.status_code == 200
    assert list(tmp_path.glob("unsigned-images-*.csv")) == []


def test_image_from_live_acs_container_shape(tmp_path: Path):
    """Match violations.ndjson: image at deployment.containers[].image.name.fullName."""
    handler = ex.UnsignedImagesDailyCsv(tmp_path)
    full = (
        "quay.io/openshift-release-dev/ocp-v5.0-art-dev@"
        "sha256:1150ffe964b31db49475aa6e6181c960f871b185785571498ace7f91ecb53e52"
    )
    alert = {
        "id": "c2634868-21e0-4141-b454-ff5651c5f649",
        "policy": {"name": POLICY, "severity": "HIGH_SEVERITY"},
        "deployment": {
            "name": "kube-controller-manager-guard",
            "namespace": "openshift-kube-controller-manager",
            "clusterName": "bm-ocp",
            "containers": [
                {
                    "name": "guard",
                    "image": {
                        "id": "sha256:1150ffe964b31db49475aa6e6181c960f871b185785571498ace7f91ecb53e52",
                        "name": {
                            "registry": "quay.io",
                            "remote": "openshift-release-dev/ocp-v5.0-art-dev",
                            "fullName": full,
                        },
                    },
                },
                {
                    "name": "other",
                    "image": {
                        "name": {
                            "fullName": "quay.io/other:should-not-win",
                        }
                    },
                },
            ],
        },
        "violations": [
            {
                "message": (
                    "Container 'guard' image signature is not verified "
                    "by the specified signature integration(s)."
                )
            }
        ],
    }
    handler.on_alert(alert, {}, {})
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    with (tmp_path / f"unsigned-images-{day}.csv").open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 1
    assert rows[0]["image"] == full
