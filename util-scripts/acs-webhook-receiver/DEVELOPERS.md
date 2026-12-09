# Developer guide: build your own ACS webhook notifier

This guide is for ACS users who want to turn Generic Webhook **alert** POSTs into
useful automation (files, tickets, chat, enrichment, and so on) with the
`webhook_core` library.

The CLI example (`acs-violation-stream.sh`) is one consumer of that library. Your own
notifier is another: write a small Python class with an `on_alert` method, pass
that class (once) to `create_webhook_app` to get an HTTP app, then run the app as
a server ACS can reach. Same intake path as the streamer; your class decides what
to do when each alert arrives.

For laptop lab wiring (tunnel, ACS Username/Password, Endpoint), see
[README.md](README.md).

**How this was written:** this guide and the script under `examples/` were
produced with AI assistance. `webhook_core` and the daily CSV example both have
automated tests (see [Example status](#example-status)).

## Package layout

```text
acs-webhook-receiver/
├── acs-violation-stream.sh   # thin wrapper → python -m webhook_core
├── webhook_core/
│   ├── __init__.py           # public exports
│   ├── __main__.py           # CLI (NDJSON stream)
│   ├── app.py                # create_webhook_app → FastAPI
│   ├── auth.py               # AuthConfig (Basic and/or Bearer)
│   ├── handler.py            # AlertHandler protocol + built-ins
│   └── parse.py              # alert envelope → (alert, extras)
├── examples/                 # copy-paste starting points
├── tests/
├── requirements.txt          # runtime (fastapi, uvicorn)
└── requirements-dev.txt      # runtime + pytest, httpx
```

| Module | Responsibility |
| --- | --- |
| `parse` | Require a JSON object with an `alert` object; everything else at the top level becomes `extras` (ACS Extra fields). |
| `auth` | Optional HTTP Basic (ACS Username/Password) and/or Bearer. |
| `handler` | Your code plugs in here via `on_alert(...)`. |
| `app` | HTTP surface: `GET /healthz`, `POST /webhook`. |

Import only what `__init__.py` exports unless you are changing the library itself:

```python
from webhook_core import (
    AlertHandler,          # Protocol (duck-typed; no base class required)
    AuthConfig,
    CompositeHandler,      # fan-out to several handlers
    StdoutStreamHandler,   # built-in NDJSON writer
    create_webhook_app,
    parse_alert_envelope,
    ParseError,
)
```

## Library contract

### HTTP (what ACS Central calls)

| Method | Path | Behavior |
| --- | --- | --- |
| `GET` | `/healthz` | Liveness. Returns `{"status":"ok"}`. |
| `POST` | `/webhook` | ACS Generic Webhook **Endpoint** must end with this path. |

`POST /webhook` expectations:

1. Auth per `AuthConfig` when configured (401 if credentials do not match).
2. Body must be JSON with an `alert` object (400 otherwise).
3. After a successful parse (and auth), the app responds **200** `{"ok": true}`.

   If `on_alert` raises, the failure is logged and the response is still 200 so
    Central can treat the notifier as healthy while you fix the handler.

### Python (what you implement)

```python
class AlertHandler(Protocol):
    def on_alert(
        self,
        alert: dict[str, Any],       # body["alert"] from ACS
        extras: dict[str, Any],      # other top-level keys (Extra fields)
        request_meta: dict[str, Any],  # {"client": ..., "user_agent": ...}
    ) -> None: ...
```

Any object with that method works (no required base class).

`create_webhook_app(handler, auth=None)` builds a small web app (FastAPI) with
those routes. OpenAPI/Swagger URLs are disabled. Request bodies are capped at
1 MiB. Start it with **uvicorn** (in `requirements.txt`). From ACS's point of
view it is a URL that accepts HTTPS POSTs.

The library accepts `AuthConfig()` with auth disabled. The streamer CLI requires
`-u`/`-P` and/or `-b`, or an explicit `--allow-insecure` for local-only
experiments. The daily CSV example follows the same auth rule.

**Alert shape:** ACS sends a nested object. Fields handlers usually read:
`alert["id"]`, `alert["policy"]["name"]`, `alert["policy"]["severity"]`,
`alert["deployment"]`, `alert["resource"]`, `alert["violations"]`. Prefer
defensive `.get()` access; Test notifications from the ACS UI are sparse.

## Minimal custom notifier

```python
from webhook_core import AuthConfig, create_webhook_app
import uvicorn

class PrintPolicyName:
    def on_alert(self, alert, extras, request_meta):
        policy = (alert.get("policy") or {}).get("name")
        print(policy, flush=True)

app = create_webhook_app(
    PrintPolicyName(),
    AuthConfig(username="acs", password="choose-a-password"),
)

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8080)
```

Point ACS Generic Webhook at `https://<reachable-host>/webhook` with the same
Username/Password, assign the notifier to the policies you care about, then run
the process.

---

## Example: flatten alerts into a daily CSV

Script: [`examples/unsigned_images_daily_csv.py`](examples/unsigned_images_daily_csv.py).

Motivating story: A user wants an automated report of one particular policy that flags unsigned images. This script would be used as a webhook notifier assigned exclusively to that particular policy. The script implements an optional `--policy-name` flag to ignore alerts from other policies, but it writes the policy name, so it could in fact be used for multiple policies. The job it performs is to pick a subset of the fields from the alert, and flatten the alert (expanding the embedded individual violations) as a CSV file, rotated on a daily basis.



### 1) How this builds on `webhook_core`

ACS Generic Webhook POSTs are handled by `create_webhook_app`. That library
parses the JSON envelope, checks Username/Password (or Bearer), and calls your
handler's `on_alert(alert, extras, request_meta)` once per alert.

This example supplies:

1. A handler class that implements `on_alert`.
2. A small `main()` that builds `AuthConfig`, wraps the handler with

   `create_webhook_app`, and serves the app with uvicorn.

Same intake path as `acs-violation-stream.sh`. The handler owns what happens
after each alert arrives.

### 2) Alert shape and the flatten loop

One ACS **alert** is usually “this policy failed on this deployment.” Inside it,
`alert["violations"]` is a list of finding messages (often one per container).

| Consumer | Unit of output |
| --- | --- |
| Streamer (`acs-violation-stream.sh`) | One NDJSON line per **alert** (the `violations` list stays nested). |
| This example | One CSV row per **violation message** (loop over `alert["violations"]`). |

If the list is empty (for example a sparse Test payload), the example writes one
summary row so the POST still appears in the file.

Each CSV row is a subset of alert fields defined in `COLUMNS`. Note how the image field is taken from
`deployment.containers[].image.name.fullName`, matching `Container '...'` in the
violation message when present.

### Design

| Concern | Choice |
| --- | --- |
| Flatten | Loop `alert["violations"]`; one CSV row per message (summary row if empty). |
| Policy filter | Off by default. Optional `--policy-name` / `POLICY_NAME` for an exact name match. |
| Persistence | Append-only CSV under an output directory. |
| Rotation | UTC daily file: `unsigned-images-YYYY-MM-DD.csv`. |
| Auth | Username/Password (or `--allow-insecure` for local-only use). |

### What lands in the CSV

| Column | Source |
| --- | --- |
| `received_at` | UTC timestamp when this process handled the POST |
| `alert_id` | `alert.id` |
| `policy` | `alert.policy.name` |
| `severity` | `alert.policy.severity` |
| `cluster` / `namespace` / `deployment` | deployment (or resource) fields when present |
| `image` | `deployment.containers[].image.name.fullName` when possible; also simpler image shapes |
| `violation` | `alert.violations[].message` |

### Run it

```bash
./examples/unsigned_images_daily_csv.py \
  --out-dir ./reports \
  -u 'choose-a-user' -P 'choose-a-password' \
  -p 8080
```

Optional: `--policy-name 'image not signed'`.

Make `/webhook` reachable from Central (see README). Assign the Generic Webhook
notifier to the policies you care about in ACS, or share one notifier and use
`--policy-name` in the handler.

```bash
ls reports/
column -s, -t < reports/unsigned-images-$(date -u +%Y-%m-%d).csv | head
```

### Variants

| Change | Idea |
| --- | --- |
| Limit to one policy | `--policy-name` (exact ACS name). |
| Richer rows | Walk more fields on each violation, or join with your CMDB. |
| Downstream | Upload the day's file, or open a ticket once per image. |
| Also stream NDJSON | `CompositeHandler([UnsignedImagesDailyCsv(...), StdoutStreamHandler()])`. |

---

## Tests

Automated tests under `tests/` cover **`webhook_core`** (parse, auth, HTTP app,
CLI) and the daily CSV example. After changing the library or example:

```bash
source .venv/bin/activate
pip install -r requirements-dev.txt
pytest -q
```

When you harden your own notifier, add a small unit test that calls `on_alert`
with a fake `alert` dict, plus one `TestClient` POST if you care about wiring.

## License / support

As-is community contribution. See the repository root README and
[CNCF Slack `#stackrox`](https://cncf.slack.com/).
