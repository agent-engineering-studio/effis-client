"""The `effis-client` command: JSON out, errors on standard error."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from effis_client import cli
from tests.conftest import NOW, Effis

BOX = "16.4,40.5,16.8,40.8"


@pytest.fixture
def offline(monkeypatch: pytest.MonkeyPatch, effis: Effis) -> Effis:
    """No network, and a fixed clock."""
    from effis_client import facts

    monkeypatch.setattr(cli, "_client", effis.client)
    original = facts.Facts.__init__

    def fixed(self: Any, client: httpx.AsyncClient, **kwargs: Any) -> None:
        original(self, client, clock=lambda: NOW, **kwargs)

    monkeypatch.setattr(facts.Facts, "__init__", fixed)
    return effis


def out(capsys: pytest.CaptureFixture[str]) -> Any:
    return json.loads(capsys.readouterr().out)


def test_perimeters_are_geojson(offline: Effis, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["perimeters", "--bbox", BOX, "--since", "2020", "--until", "2024"]) == 0
    collection = out(capsys)
    assert collection["type"] == "FeatureCollection"
    assert len(collection["features"]) == 3
    assert offline.asked[0]["typename"] == "nrt.ba.poly"


def test_perimeters_of_a_municipality_need_the_richer_layer(
    offline: Effis, capsys: pytest.CaptureFixture[str]
) -> None:
    args = ["perimeters", "--bbox", BOX, "--municipality", "Matera"]
    assert cli.main(args) == 1
    assert "add --layer modis" in capsys.readouterr().err
    assert cli.main([*args, "--layer", "modis"]) == 0
    assert len(out(capsys)["features"]) == 5
    assert offline.asked[-1]["typename"] == "ms:modis.ba.poly"
    assert cli.main(["perimeters", "--municipality", "Matera", "--layer", "modis"]) == 0
    assert len(out(capsys)["features"]) == 5
    assert "COMMUNE" in offline.asked[-1]["filter"]
    assert cli.main(["perimeters"]) == 1
    assert "say where" in capsys.readouterr().err


def test_a_cut_answer_is_said_on_standard_error(
    offline: Effis, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from effis_client import fetch_perimeters as fetch

    async def capped(*args: Any, **kwargs: Any) -> Any:
        return await fetch(*args, **kwargs, max_features=6)

    monkeypatch.setattr(cli, "fetch_perimeters", capped)
    assert cli.main(["perimeters", "--bbox", BOX]) == 0
    assert "cut at the server cap" in capsys.readouterr().err


def test_years(offline: Effis, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["years", "--municipality", "Matera", "--since", "2023"]) == 0
    answer = out(capsys)
    assert [y["year"] for y in answer["years"]] == [2023, 2024, 2026]
    assert answer["source"]["read_at"] == "2026-11-01T09:30Z"


def test_danger(offline: Effis, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["danger", "--at", "16.6,40.6", "--day", "2026-11-01"]) == 0
    assert out(capsys)["days"][0]["class"] == "Low"


def test_context(offline: Effis, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["context", "--fire", "740998"]) == 0
    sheet = out(capsys)
    assert sheet["requests"] == 22
    assert sheet["rank"]["of"] == 5
    assert cli.main(["context", "--fire", "740998", "--whole-chain"]) == 0
    assert "chain" in out(capsys)["days"][0]


def test_an_unknown_fire_is_an_error_not_a_traceback(
    offline: Effis, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["context", "--fire", "999"]) == 1
    assert capsys.readouterr().err.startswith("effis-client: no fire '999'")


def test_check_a_text_against_its_facts(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    facts, good, bad = tmp_path / "facts.json", tmp_path / "good.md", tmp_path / "bad.md"
    facts.write_text(json.dumps({"area_ha": 421.0, "fires": 5}))
    good.write_text("5 fires, 421 ha.")
    bad.write_text("5 fires, 500 ha.")
    assert cli.main(["check", str(good), str(facts)]) == 0
    assert "every number of the text is in the facts" in capsys.readouterr().out
    assert cli.main(["check", str(bad), str(facts)]) == 1
    assert capsys.readouterr().err.strip() == "numbers that are not in the facts: 500"


def test_mcp_starts_the_server(monkeypatch: pytest.MonkeyPatch) -> None:
    started: list[dict[str, Any]] = []
    monkeypatch.setattr("effis_client.mcp_server.run", lambda **kwargs: started.append(kwargs))
    assert cli.main(["mcp"]) == 0
    assert cli.main(["mcp", "--http", "--host", "0.0.0.0"]) == 0
    assert started == [
        {"http": False, "host": "127.0.0.1", "port": 8771},
        {"http": True, "host": "0.0.0.0", "port": 8771},
    ]


def test_a_missing_extra_says_what_to_install(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def gone(_: Any) -> int:
        raise ImportError("No module named 'mcp'")

    monkeypatch.setattr(cli, "_mcp", gone)
    monkeypatch.setattr(cli, "_danger", gone)
    assert cli.main(["mcp"]) == 1
    assert "pip install 'effis-client[mcp]'" in capsys.readouterr().err
    assert cli.main(["danger", "--at", "16.6,40.6"]) == 1
    assert "pip install 'effis-client[raster]'" in capsys.readouterr().err


@pytest.mark.parametrize(
    "args",
    [
        ["years", "--bbox", "16.8,40.5,16.4,40.8"],
        ["years", "--bbox", "16.4,40.5,16.8"],
        ["danger", "--at", "16.6"],
        ["danger", "--at", "16.6,40.6", "--day", "tomorrow"],
    ],
)
def test_a_malformed_argument_is_refused(
    args: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as stop:
        cli.main(args)
    assert stop.value.code == 2
    assert "effis-client" in capsys.readouterr().err


def test_the_default_client_has_a_timeout() -> None:
    assert cli._client().timeout.read == 60.0
