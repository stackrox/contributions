#!/usr/bin/env python3
"""Daily CSV notifier example built on webhook_core (unsigned-image lab story).

1) webhook_core: create_webhook_app parses the Generic Webhook JSON, checks auth,
   and calls on_alert(alert, extras, request_meta) once per alert. This file is
   an AlertHandler plus main() that serves that app with uvicorn.

2) Flatten: one ACS alert often has alert["violations"] (e.g. one message per
   container). This handler writes one CSV row per message (COLUMNS). Image for
   signature-style findings comes from
   deployment.containers[].image.name.fullName when the message names
   Container '...'. By default every policy is written; --policy-name is
   optional. The streamer keeps one NDJSON object per alert instead.

Usage (from acs-webhook-receiver/, venv active):

  ./examples/unsigned_images_daily_csv.py \\
    --out-dir ./reports \\
    -u choose-a-user -P choose-a-password -p 8080

  ./examples/unsigned_images_daily_csv.py \\
    --out-dir ./reports --policy-name 'image not signed' \\
    -u choose-a-user -P choose-a-password -p 8080

*******************************************************
For a full walkthrough of this file see DEVELOPERS.md.
*******************************************************

"""

from __future__ import annotations

import argparse
import csv
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Live ACS messages look like: Container 'guard' image signature is not verified...
_CONTAINER_IN_MSG = re.compile(r"Container '([^']+)'", re.IGNORECASE)

# Allow running without installing the package: repo root on sys.path.
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from webhook_core import AuthConfig, create_webhook_app

COLUMNS = [
    "received_at",
    "alert_id",
    "policy",
    "severity",
    "cluster",
    "namespace",
    "deployment",
    "image",
    "violation",
]


class UnsignedImagesDailyCsv:
    """Flatten ACS alerts into unsigned-images-YYYY-MM-DD.csv (UTC)."""

    def __init__(self, out_dir: Path, policy_name: str | None = None) -> None:
        self.out_dir = out_dir
        self.policy_name = policy_name or None
        self.out_dir.mkdir(parents=True, exist_ok=True)

    def on_alert(
        self,
        alert: dict[str, Any],
        extras: dict[str, Any],
        request_meta: dict[str, Any],
    ) -> None:
        del extras, request_meta  # unused; kept for AlertHandler contract
        policy = alert.get("policy") or {}
        if self.policy_name and policy.get("name") != self.policy_name:
            return

        path = self._path_for_today()
        new_file = not path.exists()
        rows = self._rows_from_alert(alert)
        with path.open("a", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=COLUMNS)
            if new_file:
                writer.writeheader()
            for row in rows:
                writer.writerow(row)

    def _path_for_today(self) -> Path:
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        return self.out_dir / f"unsigned-images-{day}.csv"

    def _rows_from_alert(self, alert: dict[str, Any]) -> list[dict[str, str]]:
        received_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        policy = alert.get("policy") or {}
        deployment = alert.get("deployment") or {}
        resource = alert.get("resource") or {}

        cluster = str(
            deployment.get("clusterName")
            or resource.get("clusterName")
            or ""
        )
        namespace = str(
            deployment.get("namespace") or resource.get("namespace") or ""
        )
        dep_name = str(deployment.get("name") or resource.get("name") or "")
        base = {
            "received_at": received_at,
            "alert_id": str(alert.get("id") or ""),
            "policy": str(policy.get("name") or ""),
            "severity": str(policy.get("severity") or ""),
            "cluster": cluster,
            "namespace": namespace,
            "deployment": dep_name,
        }

        violations = alert.get("violations") or []
        if not isinstance(violations, list) or not violations:
            return [
                {
                    **base,
                    "image": _image_from_alert(alert),
                    "violation": "",
                }
            ]

        rows: list[dict[str, str]] = []
        for item in violations:
            if not isinstance(item, dict):
                rows.append({**base, "image": "", "violation": str(item)})
                continue
            message = str(item.get("message") or item.get("Message") or "")
            container = _container_name_from_message(message)
            rows.append(
                {
                    **base,
                    "image": (
                        _image_from_violation(item)
                        or _image_from_alert(alert, container_name=container)
                    ),
                    "violation": message,
                }
            )
        return rows


def _container_name_from_message(message: str) -> str | None:
    match = _CONTAINER_IN_MSG.search(message or "")
    return match.group(1) if match else None


def _image_ref(value: Any) -> str:
    """Normalize ACS image fields to a single string (prefer fullName)."""
    if isinstance(value, str) and value:
        return value
    if not isinstance(value, dict):
        return ""
    # ACS Generic Webhook: image.name is often {registry, remote, fullName}
    name = value.get("name")
    if isinstance(name, dict):
        full = name.get("fullName") or name.get("FullName")
        if full:
            return str(full)
        registry = name.get("registry") or ""
        remote = name.get("remote") or ""
        if registry and remote:
            return f"{registry}/{remote}"
        if remote:
            return str(remote)
    elif isinstance(name, str) and name:
        return name
    full = value.get("fullName") or value.get("FullName")
    if full:
        return str(full)
    return ""


def _containers_from_alert(alert: dict[str, Any]) -> list[dict[str, Any]]:
    deployment = alert.get("deployment") or {}
    containers = deployment.get("containers") or alert.get("containers") or []
    if not isinstance(containers, list):
        return []
    return [c for c in containers if isinstance(c, dict)]


def _image_from_alert(
    alert: dict[str, Any],
    container_name: str | None = None,
) -> str:
    """Resolve image from the webhook alert.

    Live ACS signature alerts put the image on
    ``deployment.containers[].image.name.fullName``, not on the violation.
    """
    top = _image_ref(alert.get("image"))
    if top:
        return top

    containers = _containers_from_alert(alert)
    if container_name:
        for container in containers:
            name = container.get("name") or container.get("Name")
            if name == container_name:
                ref = _image_ref(container.get("image") or container.get("Image"))
                if ref:
                    return ref

    for container in containers:
        ref = _image_ref(container.get("image") or container.get("Image"))
        if ref:
            return ref

    images = alert.get("images") or []
    if isinstance(images, list):
        for image in images:
            ref = _image_ref(image)
            if ref:
                return ref
    return ""


def _image_from_violation(item: dict[str, Any]) -> str:
    for key in ("image", "Image"):
        ref = _image_ref(item.get(key))
        if ref:
            return ref
    return ""


def main() -> None:
    parser = argparse.ArgumentParser(
        description="ACS webhook: flatten alerts into a daily rotating CSV",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path(os.environ.get("CSV_OUT_DIR", "./reports")),
        help="Directory for unsigned-images-YYYY-MM-DD.csv (default: ./reports)",
    )
    parser.add_argument(
        "--policy-name",
        default=os.environ.get("POLICY_NAME") or None,
        help="Optional. If set, only alerts with this exact policy name are written",
    )
    parser.add_argument("-H", "--host", default=os.environ.get("HOST", "0.0.0.0"))
    parser.add_argument(
        "-p",
        "--port",
        type=int,
        default=int(os.environ.get("PORT", "8080")),
    )
    parser.add_argument(
        "-u",
        "--username",
        default=os.environ.get("WEBHOOK_USERNAME") or None,
    )
    parser.add_argument(
        "-P",
        "--password",
        default=os.environ.get("WEBHOOK_PASSWORD") or None,
    )
    parser.add_argument(
        "--allow-insecure",
        action="store_true",
        help="Allow listening with no auth (local only; not for public tunnels)",
    )
    args = parser.parse_args()

    if bool(args.username) != bool(args.password):
        parser.error("username and password must both be set (ACS Username/Password)")
    if not args.username and not args.allow_insecure:
        parser.error("auth required (-u/-P), or pass --allow-insecure for local-only use")

    auth = AuthConfig(username=args.username, password=args.password)
    handler = UnsignedImagesDailyCsv(args.out_dir, args.policy_name)
    app = create_webhook_app(handler, auth)

    import uvicorn

    policy_note = repr(args.policy_name) if args.policy_name else "all policies"
    print(
        f"listening on http://{args.host}:{args.port}/webhook -> {args.out_dir}/"
        f"unsigned-images-*.csv ({policy_note})",
        file=sys.stderr,
        flush=True,
    )
    if not auth.enabled:
        print(
            "warning: auth disabled (--allow-insecure); do not expose on a public tunnel",
            file=sys.stderr,
            flush=True,
        )
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
