#!/bin/sh
# Set up effis-client on this machine, without Docker: install it with every
# extra and what the demo and the notebooks need, save the perimeters of the
# municipality, say what to do next.
#
#   scripts/init.sh
#
# It needs uv (https://docs.astral.sh/uv/), which also installs Python.
set -eu
cd "$(dirname "$0")/.."

if ! command -v uv >/dev/null 2>&1; then
    echo "uv is not installed. Install it with" >&2
    echo "    curl -LsSf https://astral.sh/uv/install.sh | sh" >&2
    echo "or use Docker instead: docker compose up" >&2
    exit 1
fi

echo "Installing effis-client with every extra, the demo and the notebooks"
uv sync --all-extras --group demo --group examples

sh scripts/fetch-data.sh

cat <<'NEXT'

Ready. Now:

    make demo                              the page, on http://localhost:3006
    make lab                               the notebooks, on http://localhost:8884
    uv run effis-client --help             the command line
    uv run python                          then: import effis_client

NEXT
