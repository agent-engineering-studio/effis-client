"""A stand-in for the EFFIS server: real answers, saved once, and a count of the requests."""

from __future__ import annotations

import json
import re
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import pytest

FIXTURES = Path(__file__).parent / "fixtures"
MODIS = (FIXTURES / "modis_ba_poly.geojson").read_bytes()
TIFF = (FIXTURES / "fwi_2026-11-01.tif").read_bytes()
NO_DATA = (FIXTURES / "fwi_no_data.tif").read_bytes()

#: The box of the fixtures, around Matera.
BOX = (16.4, 40.5, 16.8, 40.8)
MATERA = (16.6, 40.6)
SEA = (17.3, 39.7)
#: When the tests read: the clock of every `Facts` here.
NOW = datetime(2026, 11, 1, 9, 30, tzinfo=UTC)
#: Days the stand-in has no raster for, like a day before the archive starts.
MISSING = {date(2026, 9, 12), date(2020, 8, 23)}


class Effis:
    """Answers like the EFFIS MapServer, and remembers what it was asked."""

    def __init__(self) -> None:
        self.asked: list[dict[str, str]] = []
        self.missing = set(MISSING)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        self.asked.append(params)
        if params.get("service") == "WFS":
            body = self.features(params.get("filter"))
            return httpx.Response(200, content=self.page(body, params))
        day = date.fromisoformat(params["TIME"])
        body = NO_DATA if day in self.missing or day > date(2026, 11, 3) else TIFF
        return httpx.Response(200, content=body, headers={"content-type": "image/tiff"})

    @staticmethod
    def features(ogc_filter: str | None) -> bytes:
        """The saved answer, filtered as the server filters: exact equalities."""
        if ogc_filter is None:
            return MODIS
        equals = re.findall(
            r"<PropertyName>(.*?)</PropertyName><Literal>(.*?)</Literal>", ogc_filter
        )
        collection = json.loads(MODIS)
        collection["features"] = [
            f
            for f in collection["features"]
            if all(f["properties"].get(name) == value for name, value in equals)
        ]
        return json.dumps(collection).encode()

    @staticmethod
    def page(body: bytes, params: dict[str, str]) -> bytes:
        """One page of the answer, as MapServer cuts it: ``startindex``, ``maxfeatures``."""
        collection = json.loads(body)
        first = int(params.get("startindex", "0"))
        size = int(params.get("maxfeatures", "5000"))
        collection["features"] = collection["features"][first : first + size]
        return json.dumps(collection).encode()

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self))


@pytest.fixture
def effis() -> Effis:
    return Effis()
