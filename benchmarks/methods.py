"""Two ways of reading the same bytes: the library, and a careful script without it.

``plain`` is not a straw man: it checks the status, parses the GeoJSON,
opens the GeoTIFF with rasterio and filters by the date column the EFFIS
page documents. It fails where the service does something a client cannot
guess, which is what the cases are about.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

import effis_client as e

Point = tuple[float, float]


@dataclass(frozen=True)
class Method:
    name: str
    description: str
    fwi: Callable[[str, bytes, Point], float | None]
    window: Callable[[bytes, date, date], int]
    years: Callable[[bytes, str], dict[int, tuple[int, float]]]
    parse: Callable[[bytes], Any]


# --- effis-client ---------------------------------------------------------------


def _fwi(content_type: str, body: bytes, point: Point) -> float | None:
    values = e.sample_fwi(e.check_tiff(content_type, body), [point])
    return None if values is None else values.get(point)


def _window(body: bytes, start: date, end: date) -> int:
    if body[:2] == b"PK":
        return len(e.filter_features(e.read_shapefile_zip(body), start=start, end=end))
    return len(e.parse_perimeters(body, start=start, end=end).features)


def _years(body: bytes, municipality: str) -> dict[int, tuple[int, float]]:
    features = e.parse_perimeters(body, start=date(2000, 1, 1), end=date(2100, 1, 1)).features
    totals = e.burnt_by_year(e.in_municipality(features, municipality))
    return {year: (t.fires, t.area_ha) for year, t in totals.items()}


def _parse(body: bytes) -> Any:
    return e.parse_perimeters(body, start=date(2000, 1, 1), end=date(2100, 1, 1))


# --- plain ----------------------------------------------------------------------


def _plain_fwi(content_type: str, body: bytes, point: Point) -> float | None:
    from rasterio.io import MemoryFile

    with MemoryFile(body) as mem, mem.open() as raster:
        row, col = raster.index(*point)
        return float(raster.read(1)[row, col])


def _plain_features(body: bytes) -> list[dict[str, Any]]:
    if body[:2] == b"PK":
        return e.read_shapefile_zip(body)
    found: list[dict[str, Any]] = json.loads(body)["features"]
    return found


def _plain_window(body: bytes, start: date, end: date) -> int:
    """The window on `firedate`, the column the documentation names."""
    kept = 0
    for feature in _plain_features(body):
        day = feature["properties"].get("firedate")
        if day and start <= date.fromisoformat(str(day)[:10]) <= end:
            kept += 1
    return kept


def _plain_years(body: bytes, municipality: str) -> dict[int, tuple[int, float]]:
    """Every year from the first to the last, the empty ones at zero: a tidy table."""
    rows = [
        f["properties"]
        for f in _plain_features(body)
        if f["properties"].get("COMMUNE") == municipality
    ]
    by_year: dict[int, tuple[int, float]] = {}
    for row in rows:
        year = int(row["FIREDATE"][:4])
        fires, area = by_year.get(year, (0, 0.0))
        by_year[year] = (fires + 1, area + float(row["AREA_HA"]))
    return {year: by_year.get(year, (0, 0.0)) for year in range(min(by_year), max(by_year) + 1)}


def _plain_parse(body: bytes) -> Any:
    return json.loads(body)


METHODS = {
    "effis-client": Method("effis-client", "this library", _fwi, _window, _years, _parse),
    "plain": Method(
        "plain",
        "httpx, json and rasterio, with the column names of the EFFIS page",
        _plain_fwi,
        _plain_window,
        _plain_years,
        _plain_parse,
    ),
}
