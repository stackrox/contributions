"""CLI: acs-violation-stream.sh / python -m webhook_core."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

USAGE = """\
Usage: acs-violation-stream.sh [options]
       python -m webhook_core [options]

Listen for ACS Generic Webhook alert POSTs and print one NDJSON
object per alert on stdout (logs on stderr).

Options:
  -h, --help              Show this help
  -H, --host ADDR         Bind address for THIS process (default: 0.0.0.0).
                          This is NOT the ACS Endpoint URL (see below).
  -p, --port PORT         Listen port (default: 8080, or PORT)
  -u, --username USER     HTTP Basic username (with -P) - matches ACS
                          Generic Webhook "Username" field
  -P, --password PASS     HTTP Basic password (with -u) - matches ACS
                          Generic Webhook "Password" field
  -b, --bearer TOKEN      Optional. Require Authorization: Bearer TOKEN
                          (ACS: Custom Header, not a dedicated ACS field)
      --allow-insecure    Allow listening with no auth (not for public tunnels)
  -o, --output FILE       Also append NDJSON lines to FILE
      --no-stdout         Do not write NDJSON to stdout

Environment (used when the matching flag is omitted):
  HOST, PORT, WEBHOOK_USERNAME, WEBHOOK_PASSWORD,
  WEBHOOK_BEARER_TOKEN, WEBHOOK_STDOUT

Auth is required by default (-u/-P and/or -b). Use --allow-insecure only for
local experiments that are not exposed on the internet.

How this maps to ACS (Generic Webhook integration)
  Prefer Username / Password in the ACS UI (Basic auth). Use the same
  values with -u / -P here:

    ./acs-violation-stream.sh -p 8080 -u acs -P 'choose-a-password'

  In ACS -> Platform Configuration -> Integrations -> Generic Webhook:
    Endpoint:   URL that CENTRAL can open, ending in /webhook.
                For a laptop lab, use a tunnel (see README), e.g.
                https://<your-tunnel>.trycloudflare.com/webhook
                Never put 0.0.0.0 in ACS - that is only a local bind
                address for -H.
    Username:   acs
    Password:   choose-a-password

  Bind vs Endpoint (common mistake):
    -H / --host 0.0.0.0  ->  "listen on all local interfaces" (streamer)
    ACS Endpoint         ->  "where Central should POST" (must be reachable
                            from the Central pod; use a tunnel URL for a
                            laptop demo)

  Optional Custom Header (only if you use -b instead of -u/-P):
    Header: Authorization
    Value:  Bearer <same as -b>

Examples:
  ./acs-violation-stream.sh -h
  ./acs-violation-stream.sh -p 8080 -u acs -P 'choose-a-password'
  ./acs-violation-stream.sh -p 8080 -u acs -P 'choose-a-password' | tee -a alerts.ndjson

  # smoke without ACS (Basic auth, same as -u/-P):
  curl -sS -X POST http://127.0.0.1:8080/webhook \\
    -u 'acs:choose-a-password' \\
    -H 'Content-Type: application/json' \\
    --data '{"alert":{"id":"t","policy":{"name":"demo"}}}'

Running with no options prints this usage and exits (does not start a server).
"""


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="acs-violation-stream.sh",
        add_help=False,
        description="ACS Generic Webhook alert receiver (NDJSON stream).",
    )
    parser.add_argument("-h", "--help", action="store_true")
    parser.add_argument("-H", "--host", default=None)
    parser.add_argument("-p", "--port", type=int, default=None)
    parser.add_argument("-b", "--bearer", default=None)
    parser.add_argument("-u", "--username", default=None)
    parser.add_argument("-P", "--password", default=None)
    parser.add_argument("-o", "--output", default=None)
    parser.add_argument("--no-stdout", action="store_true")
    parser.add_argument("--allow-insecure", action="store_true")
    return parser


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    if argv is None:
        argv = sys.argv[1:]
    if len(argv) == 0:
        print(USAGE, file=sys.stderr)
        print(
            "error: no options given; pass -h for help, or e.g. "
            "-p 8080 -u acs -P 'choose-a-password' to listen",
            file=sys.stderr,
        )
        raise SystemExit(2)

    parser = build_parser()
    args, unknown = parser.parse_known_args(argv)
    if unknown:
        print(USAGE, file=sys.stderr)
        print(f"error: unknown arguments: {' '.join(unknown)}", file=sys.stderr)
        raise SystemExit(2)
    if args.help:
        print(USAGE)
        raise SystemExit(0)

    host = args.host if args.host is not None else os.environ.get("HOST", "0.0.0.0")
    port = args.port if args.port is not None else int(os.environ.get("PORT", "8080"))
    bearer = args.bearer if args.bearer is not None else os.environ.get("WEBHOOK_BEARER_TOKEN") or None
    username = args.username if args.username is not None else os.environ.get("WEBHOOK_USERNAME") or None
    password = args.password if args.password is not None else os.environ.get("WEBHOOK_PASSWORD") or None

    if bool(username) != bool(password):
        print(USAGE, file=sys.stderr)
        print("error: username and password must both be set (ACS Username/Password)", file=sys.stderr)
        raise SystemExit(2)

    write_stdout = False if args.no_stdout else _env_bool("WEBHOOK_STDOUT", True)
    output = Path(args.output) if args.output else None
    if not write_stdout and output is None:
        print(USAGE, file=sys.stderr)
        print("error: nothing to write; omit --no-stdout or pass -o FILE", file=sys.stderr)
        raise SystemExit(2)

    auth_configured = bool(bearer) or bool(username)
    if not auth_configured and not args.allow_insecure:
        print(USAGE, file=sys.stderr)
        print(
            "error: auth required (-u/-P and/or -b), or pass --allow-insecure "
            "for local-only experiments",
            file=sys.stderr,
        )
        raise SystemExit(2)

    args.host = host
    args.port = port
    args.bearer = bearer or None
    args.username = username or None
    args.password = password or None
    args.write_stdout = write_stdout
    args.output_path = output
    return args


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)

    # Import server deps only after CLI validation so --help stays light.
    try:
        import uvicorn

        from .app import create_webhook_app
        from .auth import AuthConfig
        from .handler import StdoutStreamHandler
    except ImportError as exc:
        print(
            "acs-violation-stream.sh: missing dependency "
            f"({exc}). Run: pip install -r requirements.txt",
            file=sys.stderr,
        )
        raise SystemExit(1) from exc

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )

    try:
        auth = AuthConfig(
            bearer_token=args.bearer,
            username=args.username,
            password=args.password,
        )
    except ValueError as exc:
        print(USAGE, file=sys.stderr)
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc

    handler = StdoutStreamHandler(
        write_stdout=args.write_stdout,
        output_path=args.output_path,
    )
    app = create_webhook_app(handler, auth)

    print(f"listening http://{args.host}:{args.port}/webhook", file=sys.stderr)
    print(
        "note: ACS Endpoint must be a URL Central can reach - "
        "do not paste 0.0.0.0 into ACS (that is only this process bind address). "
        "Laptop lab: use a tunnel URL + /webhook (see README).",
        file=sys.stderr,
    )
    if not auth.enabled:
        print(
            "warning: webhook auth disabled (--allow-insecure); "
            "do not expose this on a public tunnel",
            file=sys.stderr,
        )

    # Keep access/error logs on stderr; do not touch stdout (NDJSON).
    log_config = {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "default": {
                "()": "uvicorn.logging.DefaultFormatter",
                "fmt": "%(levelprefix)s %(message)s",
                "use_colors": False,
            },
            "access": {
                "()": "uvicorn.logging.AccessFormatter",
                "fmt": '%(levelprefix)s %(client_addr)s - "%(request_line)s" %(status_code)s',
                "use_colors": False,
            },
        },
        "handlers": {
            "default": {
                "formatter": "default",
                "class": "logging.StreamHandler",
                "stream": "ext://sys.stderr",
            },
            "access": {
                "formatter": "access",
                "class": "logging.StreamHandler",
                "stream": "ext://sys.stderr",
            },
        },
        "loggers": {
            "uvicorn": {"handlers": ["default"], "level": "INFO", "propagate": False},
            "uvicorn.error": {"handlers": ["default"], "level": "INFO", "propagate": False},
            "uvicorn.access": {"handlers": ["access"], "level": "INFO", "propagate": False},
            "webhook_core": {"handlers": ["default"], "level": "INFO", "propagate": False},
        },
    }

    uvicorn.run(
        app,
        host=args.host,
        port=args.port,
        log_config=log_config,
    )


if __name__ == "__main__":
    main()
