"""The MCP server: the facts as tools, and errors an assistant can read."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx
import pytest
from mcp import Client
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from effis_client import EffisError
from effis_client import mcp_server as m
from tests.conftest import Effis

BOX = {"west": 16.4, "south": 40.5, "east": 16.8, "north": 40.8}


def words(result: Any) -> str:
    return "".join(getattr(block, "text", "") for block in result.content)


def ask(effis: Effis, tool: str, arguments: dict[str, Any]) -> Any:
    async def call() -> Any:
        async with Client(m.create_server(effis.client)) as client:
            return await client.call_tool(tool, arguments)

    return asyncio.run(call())


def test_the_tools_are_the_facts(effis: Effis) -> None:
    async def names() -> list[str]:
        async with Client(m.create_server(effis.client)) as client:
            return sorted(tool.name for tool in (await client.list_tools()).tools)

    assert asyncio.run(names()) == ["burnt_areas", "fire_context", "fire_danger"]
    assert effis.asked == []  # nothing is asked before the first question


def test_burnt_areas(effis: Effis) -> None:
    result = ask(effis, "burnt_areas", {"municipality": "Matera", "since": 2023})
    answer = json.loads(words(result))
    assert not result.is_error
    assert [y["year"] for y in answer["years"]] == [2023, 2024, 2026]
    assert answer["source"]["layer"] == "ms:modis.ba.poly"
    boxed = json.loads(words(ask(effis, "burnt_areas", BOX)))
    assert boxed["fires"] == 6
    nowhere = ask(effis, "burnt_areas", {})
    assert nowhere.is_error and "say where" in words(nowhere)


def test_fire_danger(effis: Effis) -> None:
    answer = json.loads(
        words(ask(effis, "fire_danger", {"lon": 16.6, "lat": 40.6, "day": "2026-11-01"}))
    )
    assert answer["days"][0]["class"] == "Low"
    assert answer["requests"] == 6


def test_fire_context(effis: Effis) -> None:
    answer = json.loads(words(ask(effis, "fire_context", {"fire_id": "740998"})))
    assert answer["fire"]["area_ha"] == 67.0
    assert answer["rank"]["of"] == 5
    assert answer["requests"] == 22


def test_what_the_library_refuses_reaches_the_model_as_words(effis: Effis) -> None:
    unknown = ask(effis, "fire_context", {"fire_id": "999"})
    assert unknown.is_error and "no fire '999'" in words(unknown)
    bad_day = ask(effis, "fire_danger", {"lon": 16.6, "lat": 40.6, "day": "tomorrow"})
    assert bad_day.is_error and "Invalid isoformat" in words(bad_day)


def test_the_instructions_forbid_inventing_numbers() -> None:
    rules = " ".join(m.INSTRUCTIONS.split())
    assert "must come from a tool result" in rules
    assert "not zero" in rules
    assert "not an alert" in rules


def test_guard() -> None:
    async def fails(exc: Exception) -> None:
        raise exc

    for exc, said in [
        (EffisError("LayerNotDefined"), "LayerNotDefined"),
        (ValueError("not a day"), "not a day"),
        (httpx.ConnectError("no route"), r"did not answer .*try again in a minute"),
        (ImportError("No module named 'rasterio'"), r"pip install 'effis-client\[mcp\]'"),
    ]:
        with pytest.raises(ToolError, match=said):
            asyncio.run(m._guard(fails(exc)))


def test_the_client_is_built_once_and_closed_at_the_end(effis: Effis) -> None:
    built: list[httpx.AsyncClient] = []

    def build() -> httpx.AsyncClient:
        built.append(effis.client())
        return built[-1]

    async def conversation() -> None:
        async with Client(m.create_server(build)) as client:
            await client.call_tool("burnt_areas", BOX)
            await client.call_tool("burnt_areas", BOX)
            assert len(built) == 1 and not built[0].is_closed
        async with Client(m.create_server(build)):
            pass  # no question, nothing to close

    asyncio.run(conversation())
    assert len(built) == 1 and built[0].is_closed
    assert len(effis.asked) == 1


def test_run_serves_on_standard_input_or_over_http(monkeypatch: pytest.MonkeyPatch) -> None:
    served: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(
        MCPServer, "run", lambda self, transport, **kwargs: served.append((transport, kwargs))
    )
    m.run()
    m.run(http=True, host="0.0.0.0")
    assert served == [("stdio", {}), ("streamable-http", {"host": "0.0.0.0", "port": 8771})]
    assert m._client().timeout.read == 60.0
