"""The demo: the burnt areas of a municipality and today's official fire danger.

One small server: a few URLs that ask the library, and the page that draws
them (``demo/web``). It keeps nothing on disk and has no login.

    uv run --extra raster --group demo uvicorn --app-dir demo api:app --port 3006

The page is narrow on purpose. It shows what EFFIS publishes about one
place: the fires it mapped over the years, and the official danger class of
the weather today. It shows no satellite hotspot, no risk for the place and
no alert: those are other products.

    EFFIS_CLIENT_PLACE      the municipality, as EFFIS writes it (default Matera)
    EFFIS_CLIENT_PROVINCE   to tell two places of the same name apart
    EFFIS_CLIENT_LAT, EFFIS_CLIENT_LON
                            where the danger is read (default: the town of Matera)
    EFFIS_CLIENT_TITLE      the name in the header (default: "Comune di <place>")
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

import effis_client
from effis_client import EffisError, Facts

WEB = Path(__file__).parent / "web"
#: How long an answer is kept before EFFIS is asked again, in seconds.
TTL_S = 1800.0


def config() -> dict[str, Any]:
    place = os.environ.get("EFFIS_CLIENT_PLACE") or "Matera"
    return {
        "place": place,
        "province": os.environ.get("EFFIS_CLIENT_PROVINCE") or None,
        "title": os.environ.get("EFFIS_CLIENT_TITLE") or f"Comune di {place}",
        "lat": float(os.environ.get("EFFIS_CLIENT_LAT") or 40.6664),
        "lon": float(os.environ.get("EFFIS_CLIENT_LON") or 16.6043),
        "version": effis_client.__version__,
    }


@asynccontextmanager
async def lifespan(app: Starlette) -> AsyncIterator[None]:
    async with httpx.AsyncClient(timeout=60.0) as client:
        app.state.client = client
        app.state.facts = Facts(client)
        app.state.born = datetime.now(UTC)
        yield


def facts(request: Request) -> Facts:
    """The facts of the app, made new when they are older than the TTL."""
    state = request.app.state
    if (datetime.now(UTC) - state.born).total_seconds() > TTL_S:
        state.facts, state.born = Facts(state.client), datetime.now(UTC)
    found: Facts = state.facts
    return found


def _number(request: Request, name: str, default: float) -> float:
    raw = request.query_params.get(name)
    return default if raw is None else float(raw)


async def health(_: Request) -> Response:
    return JSONResponse({"ok": True, "version": effis_client.__version__})


async def settings(_: Request) -> Response:
    return JSONResponse(config())


async def burnt(request: Request) -> Response:
    place = config()
    answer = await facts(request).burnt_areas(
        municipality=request.query_params.get("municipality") or place["place"],
        province=request.query_params.get("province") or place["province"],
    )
    return JSONResponse(answer)


async def perimeters(request: Request) -> Response:
    place = config()
    features = await facts(request).perimeters(
        municipality=request.query_params.get("municipality") or place["place"]
    )
    return JSONResponse({"type": "FeatureCollection", "features": features})


async def danger(request: Request) -> Response:
    place = config()
    answer = await facts(request).danger(
        _number(request, "lon", place["lon"]), _number(request, "lat", place["lat"])
    )
    return JSONResponse(answer)


async def fire(request: Request) -> Response:
    fire_id = request.query_params.get("id")
    if not fire_id:
        raise ValueError("which fire: ?id=")
    return JSONResponse(await facts(request).fire_context_of(fire_id))


async def refused(_: Request, exc: Exception) -> Response:
    """What the library refuses, and what EFFIS did not answer, as words."""
    status = 502 if isinstance(exc, httpx.HTTPError) else 400
    said = f"EFFIS did not answer: {exc!r}" if status == 502 else str(exc)
    return JSONResponse({"error": said}, status_code=status)


app = Starlette(
    lifespan=lifespan,
    routes=[
        Route("/api/health", health),
        Route("/api/config", settings),
        Route("/api/burnt", burnt),
        Route("/api/perimeters", perimeters),
        Route("/api/danger", danger),
        Route("/api/fire", fire),
        Mount("/", StaticFiles(directory=WEB, html=True)),
    ],
    exception_handlers={EffisError: refused, ValueError: refused, httpx.HTTPError: refused},
)
