"""The MCP server: burnt areas and official fire danger as tools an assistant can call.

``effis-client mcp`` speaks the Model Context Protocol on standard input and
output; ``effis-client mcp --http`` serves it over HTTP (port 8771). It
needs the ``mcp`` extra (``pip install "effis-client[mcp]"``) and no key:
the data are open. To add it to Claude Code::

    claude mcp add effis-client -- uvx --from "effis-client[mcp]" effis-client mcp

The tools are the methods of :class:`effis_client.facts.Facts`:

* ``burnt_areas``: fires and hectares per year over a box or in a
  municipality, what burnt, and how far the list reaches.
* ``fire_danger``: the official EFFIS fire danger at a point, today and the
  next two days.
* ``fire_context``: one fire, and the official danger of the days that led
  to it.

Every answer names the layer it was read from and when: the model words the
answer, it does not compute it. What the library refuses reaches the model
as an error it can read and act on.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import date
from typing import Any

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from effis_client.errors import EffisError
from effis_client.facts import Facts

#: The port of ``effis-client mcp --http``: no other library of the family uses it.
HTTP_PORT = 8771

INSTRUCTIONS = """\
Burnt areas and official fire danger in Europe, from the open services of the
European Forest Fire Information System (EFFIS).

Rules for whoever answers with these tools:

- Every number you give must come from a tool result. Do not estimate, add
  up, average or extrapolate numbers yourself.
- Say where a number comes from: each result has the layer and the time it
  was read under "source", and each day of fire danger its own "read_at".
- "available": false means EFFIS has no raster for that day. "on_land": false
  means the point falls on the sea mask. In both cases the value is null: it
  is not zero and it is not low danger. Say it is not available.
- A year that is not listed has no fire in the layer. That is not the same
  as no fire: the layer starts in the year under "trust.first_year", and
  EFFIS maps fires under about 30 ha only in part.
- Hectares are the ones EFFIS states. Rows are revised after the fire
  ("last_update"): a number can change later.
- The danger class is the official EFFIS class of the weather (Low,
  Moderate, High, Very High, Extreme, Very Extreme), with the same thresholds
  over all of Europe. It says nothing of what can burn at a place. It is not
  an alert and not a risk for a place.
- The FWI of a day is a model run on a weather forecast and is revised: a
  value read today for a past day can differ from the one published then.
- "rank" in fire_context compares a fire with the others of its municipality
  that are in the box that was read: say "among the fires EFFIS lists there".
- For danger to people, point to the regional civil protection and to 112.

Data: EFFIS, Copernicus Emergency Management Service, CC BY 4.0.
"""


def create_server(client: Callable[[], httpx.AsyncClient] | None = None) -> MCPServer[Any]:
    """The MCP server, its tools bound to one :class:`effis_client.facts.Facts`.

    ``client`` builds the HTTP client on the first call (default: an
    ``httpx.AsyncClient`` with a 60 s timeout).
    """
    from effis_client import __version__

    state: dict[str, Any] = {}

    def facts() -> Facts:
        if "facts" not in state:
            state["client"] = (client or _client)()
            state["facts"] = Facts(state["client"])
        found: Facts = state["facts"]
        return found

    @asynccontextmanager
    async def lifespan(_: MCPServer[Any]) -> AsyncIterator[None]:
        try:
            yield
        finally:
            opened = state.pop("client", None)
            if opened is not None:
                await opened.aclose()

    server: MCPServer[Any] = MCPServer(
        name="effis-client",
        title="Burnt areas and fire danger (EFFIS)",
        instructions=INSTRUCTIONS,
        website_url="https://agentengineering.it/effis-client/",
        version=__version__,
        lifespan=lifespan,
    )

    @server.tool()
    async def burnt_areas(
        municipality: str | None = None,
        province: str | None = None,
        west: float | None = None,
        south: float | None = None,
        east: float | None = None,
        north: float | None = None,
        since: int | None = None,
    ) -> dict[str, Any]:
        """Fires and burnt hectares per year in a municipality, or over a box.

        ``municipality`` is the name exactly as EFFIS writes it, capitals
        included ("Matera", "Gioia del Colle"); ``province`` tells two places
        of the same name apart. Or give a box in degrees (WGS84) with all of
        ``west``, ``south``, ``east``, ``north``. ``since`` is a year. The
        answer lists the years that have fires, every fire with its id, the
        largest, the land cover that burnt (percent of the hectares) and,
        under ``trust``, how far the list reaches. No fire listed is not
        proof of no fire: read ``notes``.
        """
        box = (west, south, east, north)
        bbox = None if None in box else box
        return await _guard(
            facts().burnt_areas(
                municipality=municipality,
                province=province,
                bbox=bbox,  # type: ignore[arg-type]
                since=since,
            )
        )

    @server.tool()
    async def fire_danger(lon: float, lat: float, day: str | None = None) -> dict[str, Any]:
        """The official EFFIS fire danger at a point: a day and the two after it.

        ``lon`` and ``lat`` in degrees (WGS84); ``day`` is YYYY-MM-DD, today
        when left out. For each day: the Fire Weather Index and its official
        class, or ``available`` false when EFFIS has no raster for it.
        """

        async def answer() -> dict[str, Any]:
            when = None if day is None else date.fromisoformat(day)
            return await facts().danger(lon, lat, day=when)

        return await _guard(answer())

    @server.tool()
    async def fire_context(fire_id: str, whole_chain: bool = False) -> dict[str, Any]:
        """One fire, and the official fire danger of the eight days that led to it.

        ``fire_id`` is an id burnt_areas listed. The answer has the fire (day,
        hectares, land cover), the FWI and its class at the centre of the
        perimeter on the start day and the seven days before, and where the
        fire stands by area among those of its municipality. The rasters
        start on 31 May 2024: for an older fire every day is not available.
        ``whole_chain`` reads the six components for every day: 50 requests
        instead of 22.
        """
        return await _guard(facts().fire_context_of(fire_id, chain_every_day=whole_chain))

    return server


def run(*, http: bool = False, host: str = "127.0.0.1", port: int = HTTP_PORT) -> None:
    """Serve until the client hangs up: on standard input and output, or over HTTP."""
    # httpx logs every request: too much for a log.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    server = create_server()
    if http:
        server.run("streamable-http", host=host, port=port)
    else:
        server.run("stdio")


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=60.0)


async def _guard[T](call: Awaitable[T]) -> T:
    """What the library refuses, as an error the agent can read and act on."""
    try:
        return await call
    except (EffisError, ValueError) as exc:
        raise ToolError(str(exc)) from exc
    except httpx.HTTPError as exc:
        raise ToolError(f"EFFIS did not answer ({exc!r}): try again in a minute") from exc
    except ImportError as exc:
        raise ToolError(f"{exc}: pip install 'effis-client[mcp]'") from exc


__all__ = ["HTTP_PORT", "INSTRUCTIONS", "create_server", "run"]
