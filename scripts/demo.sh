#!/bin/sh
# Run the demo without Docker, until Ctrl-C: one server for the page and the
# few URLs it asks (demo/api.py).
#
#   scripts/demo.sh
#
#   EFFIS_CLIENT_PORT   the port of the page (default 3006)
#
# It needs uv.
set -eu
cd "$(dirname "$0")/.."

PORT="${EFFIS_CLIENT_PORT:-3006}"
echo "The demo: http://localhost:$PORT"
exec uv run --all-extras --group demo uvicorn --app-dir demo api:app --port "$PORT"
