#!/usr/bin/env bash
# Thin wrapper; flag parsing lives in python -m webhook_core.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
export PYTHONPATH="${ROOT}${PYTHONPATH:+:${PYTHONPATH}}"

usage_setup() {
  cat >&2 <<EOF
acs-violation-stream.sh: Python environment is not ready.

From this directory, create a venv and install deps (Python 3.11+):

  cd "${ROOT}"
  python3 -m venv .venv          # use Homebrew python3 if system python is 3.9
  source .venv/bin/activate
  pip install -r requirements.txt
  ./acs-violation-stream.sh --help
  ./acs-violation-stream.sh -p 8080 -u 'choose-a-user' -P 'choose-a-password'

EOF
}

# Prefer the project venv when present.
if [[ -x "${ROOT}/.venv/bin/python" ]]; then
  PYTHON="${ROOT}/.venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
  PYTHON="$(command -v python3)"
else
  echo "acs-violation-stream.sh: python3 not found on PATH" >&2
  usage_setup
  exit 1
fi

# Version gate (3.11+).
if ! "${PYTHON}" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
  ver="$("${PYTHON}" -c 'import sys; print(".".join(map(str, sys.version_info[:3])))')"
  echo "acs-violation-stream.sh: need Python 3.11+ (using: ${PYTHON} (${ver}))" >&2
  usage_setup
  exit 1
fi

# Dependency gate (avoid a long FastAPI/uvicorn traceback).
if ! "${PYTHON}" -c 'import fastapi, uvicorn' 2>/dev/null; then
  echo "acs-violation-stream.sh: missing packages (fastapi, uvicorn)." >&2
  usage_setup
  exit 1
fi

exec "${PYTHON}" -m webhook_core "$@"
