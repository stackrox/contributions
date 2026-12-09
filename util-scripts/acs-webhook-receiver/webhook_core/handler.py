"""Alert handler protocol and built-in stdout NDJSON handler."""

from __future__ import annotations

import json
import logging
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol, TextIO, runtime_checkable

log = logging.getLogger("webhook_core")


@runtime_checkable
class AlertHandler(Protocol):
    def on_alert(
        self,
        alert: dict[str, Any],
        extras: dict[str, Any],
        request_meta: dict[str, Any],
    ) -> None: ...


@dataclass
class StdoutStreamHandler:
    """Write one NDJSON object per alert to a stream (default: stdout)."""

    stream: TextIO = field(default_factory=lambda: sys.stdout)
    output_path: Path | None = None
    write_stdout: bool = True

    def on_alert(
        self,
        alert: dict[str, Any],
        extras: dict[str, Any],
        request_meta: dict[str, Any],
    ) -> None:
        record = {
            "received_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "extras": extras,
            "alert": alert,
            "request": request_meta,
        }
        line = json.dumps(record, separators=(",", ":"), default=str)
        if self.write_stdout:
            self.stream.write(line + "\n")
            self.stream.flush()
        if self.output_path is not None:
            self.output_path.parent.mkdir(parents=True, exist_ok=True)
            with self.output_path.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")


@dataclass
class CompositeHandler:
    """Call multiple handlers in order; one failure does not skip the rest."""

    handlers: list[AlertHandler]

    def on_alert(
        self,
        alert: dict[str, Any],
        extras: dict[str, Any],
        request_meta: dict[str, Any],
    ) -> None:
        for handler in self.handlers:
            try:
                handler.on_alert(alert, extras, request_meta)
            except Exception:
                log.exception(
                    "handler %s failed; continuing with remaining handlers",
                    type(handler).__name__,
                )
