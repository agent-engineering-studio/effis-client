# effis-client with every extra: the library, the command line, the MCP server
# and the demo (demo/api.py and the page in demo/web).
#
#   docker compose up            the demo, on http://localhost:3006
#   docker build -t effis-client:local .
FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /bin/uv

# rasterio brings its own GDAL, which needs libexpat from the system.
RUN apt-get update && apt-get install -y --no-install-recommends libexpat1 \
    && rm -rf /var/lib/apt/lists/*

ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_NO_CACHE=1 \
    PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    MPLBACKEND=Agg

WORKDIR /app

# The dependencies first: this layer is rebuilt only when they change.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --all-extras --group demo --group examples --no-install-project

COPY README.md LICENSE ./
COPY src src
RUN uv sync --locked --no-dev --all-extras --group demo --group examples --no-editable

# Fail the build, not the first run, if a system library is missing.
RUN python -c "import rasterio, shapely, pyogrio, mcp, starlette, uvicorn, effis_client"

COPY demo demo
COPY notebooks notebooks
COPY scripts scripts

RUN useradd --create-home effis && mkdir /data && chown -R effis /data /app/notebooks
USER effis
VOLUME /data

EXPOSE 3006 8771 8884
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:3006/api/health', timeout=4)"]

CMD ["uvicorn", "--app-dir", "demo", "api:app", "--host", "0.0.0.0", "--port", "3006"]
