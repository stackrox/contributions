# ACS webhook receiver

Tutorial sample for building an [ACS Generic Webhook](https://docs.redhat.com/en/documentation/red_hat_advanced_cluster_security_for_kubernetes/4.11/html/integrating/integrate-using-generic-webhooks) **alert** receiver in Python. It includes a small reusable library and two working examples.

The first is a shell script streamer: it prints each alert as it arrives ([NDJSON](https://github.com/ndjson/ndjson-spec) on stdout). The second is a Python utility, documented as a tutorial on how to build your own violation parser. By itself it is also useful: it picks a few alert fields, flattens the alert (which can include multiple violations), and writes each violation to a CSV file that rotates daily if you leave it running.

The library lives in `webhook_core` (`create_webhook_app`, auth, `on_alert`). This README is the laptop lab path (Cloudflare Tunnel + ACS Username/Password). [DEVELOPERS.md](DEVELOPERS.md) covers the HTTP and handler contract if you want to write your own consumer, including the daily CSV example in more detail.

Provided **as-is** without warranty or support from Red Hat (same as the rest of this contributions repository).

## What you get

| Piece | Role |
| --- | --- |
| `webhook_core/` | Reusable library: parse alert envelope, auth, `AlertHandler`, `create_webhook_app` |
| `acs-violation-stream.sh` | Streamer CLI: one NDJSON object per alert on stdout |
| `examples/unsigned_images_daily_csv.py` | Flatten violations into a daily CSV (optional `--policy-name`) |
| [DEVELOPERS.md](DEVELOPERS.md) | Library contract and the flatten-example walkthrough |

## Requirements

- Python 3.11+
- A URL for `/webhook` that **ACS Central can open**. Listening on your laptop alone is not enough if Central runs in a remote cluster. For a laptop demo, use a tunnel such as Cloudflare (below).

## Install

```bash
cd util-scripts/acs-webhook-receiver
python3 -m venv .venv   # or: /opt/homebrew/bin/python3.14 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt          # run the streamer / library
# pip install -r requirements-dev.txt    # also pytest + httpx (for tests)
```

## Laptop lab: streamer + Cloudflare Tunnel + ACS

Central (in a remote cluster) cannot reach `localhost` or `0.0.0.0` on your Mac. A quick Cloudflare tunnel gives Central a public HTTPS URL that forwards to your local streamer.

Prefer **Username / Password** - those are the fields ACS Generic Webhook exposes in the UI.

### 1. Start the streamer (Terminal A)

```bash
cd util-scripts/acs-webhook-receiver
source .venv/bin/activate
./acs-violation-stream.sh -p 8080 -u 'choose-a-user' -P 'choose-a-password'
```

Leave this running. Logs go to **stderr**; each alert is one NDJSON object on **stdout**.

Optional: capture or filter stdout:

```bash
./acs-violation-stream.sh -p 8080 -u 'choose-a-user' -P 'choose-a-password' -o alerts.ndjson --no-stdout

./acs-violation-stream.sh -p 8080 -u 'choose-a-user' -P 'choose-a-password' | tee -a alerts.ndjson

./acs-violation-stream.sh -p 8080 -u 'choose-a-user' -P 'choose-a-password' | jq -c '{id: .alert.id, policy: .alert.policy.name, sev: .alert.policy.severity}'
```

With **no options**, the command prints usage and exits (it does not start listening).

### 2. Start Cloudflare Tunnel (Terminal B)

Install once (macOS Homebrew): `brew install cloudflared`

```bash
cloudflared tunnel --url http://127.0.0.1:8080
```

When the tunnel is ready, cloudflared prints a box with a URL like:

```text
2026-12-08T17:52:36Z INF +--------------------------------------------------------------------------------------------+
2026-12-08T17:52:36Z INF |  Your quick Tunnel has been created! Visit it at (it may take some time to be reachable):  |
2026-12-08T17:52:36Z INF |  https://<your tunnel>.trycloudflare.com                                         |
2026-12-08T17:52:36Z INF +--------------------------------------------------------------------------------------------+

```

Wait about 10 seconds after that line appears (DNS for new `*.trycloudflare.com` names can lag). Then check:

```bash
curl -sS "https://<your tunnel>.trycloudflare.com/healthz"
```

You should get a small JSON health response. If `curl` says it cannot resolve the host, wait a bit longer or retry with public DNS (`dig @1.1.1.1 +short` `.trycloudflare.com`).

**ACS Endpoint** is that hostname **plus** `/webhook`:

```text
https://<your tunnel>.trycloudflare.com/webhook
```

**IMPORTANT**

Restarting cloudflared usually issues a **new** hostname - update the ACS Endpoint when that happens.

Noise in cloudflared logs ("Thank you for trying...", "Cannot determine default configuration path") is normal for quick tunnels and is not a failure.

### 3. Configure ACS Generic Webhook

| ACS Generic Webhook UI       | This streamer                                      |
| ---------------------------- | -------------------------------------------------- |
| **Endpoint**                 | `https://<trycloudflare-host>/webhook` from step 2 |
| **Username**                 | same as `-u` (example: `choose-a-user`)            |
| **Password**                 | same as `-P` (example: `choose-a-password`)        |
| **Custom Header** (optional) | Only if you use `-b` instead of Username/Password  |

Steps in the ACS UI:

1. **Platform Configuration → Integrations → Generic Webhook → New integration** (or edit).
2. Set **Endpoint** to `https://...trycloudflare.com/webhook`.
3. Set **Username** / **Password** to match `-u` / `-P`.
4. **Test**, then **Save**. You should see one NDJSON line on the streamer stdout (Test payloads are sparse; that is expected).
5. **Policy Management → assign this notifier** to a policy you care about.

### Bind address vs ACS Endpoint

| | Meaning |
| --- | --- |
| `./acs-violation-stream.sh -H 0.0.0.0 -p 8080 ...` | Accept connections on port 8080 on this machine |
| `cloudflared tunnel --url http://127.0.0.1:8080` | Bridges ACS to the streamer: Central POSTs to the public `https://...trycloudflare.com/webhook` URL; cloudflared forwards to local `:8080` |
| ACS **Endpoint** | Where **Central** opens a TCP connection (tunnel URL + `/webhook`) |



### Flags and environment

| Flag | Environment | Default / notes |
| --- | --- | --- |
| `-H` / `--host` | `HOST` | Bind address for this process (`0.0.0.0` = all local interfaces). **Not** the ACS Endpoint. |
| `-p` / `--port` | `PORT` | `8080` |
| `-u` / `--username` | `WEBHOOK_USERNAME` | ACS Generic Webhook **Username** |
| `-P` / `--password` | `WEBHOOK_PASSWORD` | ACS Generic Webhook **Password** |
| `-b` / `--bearer` | `WEBHOOK_BEARER_TOKEN` | Optional. ACS has no "bearer" field - use **Custom Header** `Authorization: Bearer ...` if you choose this instead of Username/Password |
| `--allow-insecure` | - | Allow listening with **no** auth (local experiments only; not for public tunnels) |
| `-o` / `--output FILE` | - | also append NDJSON to FILE |
| `--no-stdout` | `WEBHOOK_STDOUT=0` | Do **not** write NDJSON to stdout (requires `-o FILE`) |

Auth is required by default (`-u`/`-P` and/or `-b`). Username and password must both be set or both omitted. Flags override environment variables.

## Use the library without the CLI

```python
from webhook_core import AuthConfig, create_webhook_app

class MyHandler:
    def on_alert(self, alert, extras, request_meta):
        print(alert.get("policy", {}).get("name"), flush=True)

app = create_webhook_app(MyHandler(), AuthConfig(username="acs", password="choose-a-password"))
# serve `app` with uvicorn (or mount it in your own process)
```

After a successful parse/auth, the app returns HTTP **200** even if `on_alert` raises (errors are logged). That avoids Central treating a demo-side failure as a lasting notifier outage.

## Tests

```bash
source .venv/bin/activate
pip install -r requirements-dev.txt
pytest -q
```

## License / support

As-is community contribution. See the repository root README.
