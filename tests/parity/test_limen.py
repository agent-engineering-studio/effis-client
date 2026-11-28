"""Parity with the Limen code these functions were moved from.

Skipped unless Limen is importable: run it with Limen's interpreter and
this checkout's sources (``make parity``). Limen is only read. Checked
against Limen at 3b0e1ee.
"""

from __future__ import annotations

import asyncio
import io
import zipfile
from datetime import date
from itertools import product
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("limen")

import geopandas as gpd
import pyogrio
from limen.cli import fwi_confronto
from limen.data.repos.fwi_state_repo import GiornoCatena
from limen.integrations.effis import fire_client, fwi_wms, sync_job
from shapely.geometry import Polygon, mapping

from effis_client import (
    COMPONENTS,
    EffisError,
    check_tiff,
    filter_features,
    fwi_chain,
    perimeter_attributes,
    read_shapefile_zip,
    sample_fwi,
)

FIXTURES = Path(__file__).parent.parent / "fixtures"


def square(west: float, south: float, size: float = 0.1) -> Polygon:
    return Polygon(
        [(west, south), (west + size, south), (west + size, south + size), (west, south + size)]
    )


GEOMETRY: dict[str, Any] = dict(mapping(square(15.0, 41.0)))

FEATURES: list[dict[str, Any]] = [
    {"id": "top", "properties": {"id": "prop", "OBJECTID": 3}},
    {"properties": {"id": "prop", "OBJECTID": 3}},
    {"properties": {"OBJECTID": 3}},
    {"id": 0, "properties": {"OBJECTID": 3}},
    {"id": "a", "properties": {"initialdate": "2012-06-18 01:00:00", "area": "160"}},
    {"id": "a", "properties": {"firedate": "2024-08-15", "area_ha": 12.5}},
    {"id": "a", "properties": {"FIREDATE": "2024-08-15T10:00:00Z", "AREA_HA": "7"}},
    {"id": "a", "properties": {"fire_date": "2024-08-15", "AREA": 3}},
    {"id": "a", "properties": {"initialdate": "", "firedate": "2021-07-01"}},
    {"id": "a", "properties": {"initialdate": "soon", "firedate": "2021-07-01"}},
    {"id": "a", "properties": {"area": "n/a"}},
    {"id": "a", "properties": {"area": "", "area_ha": "7.5"}},
    {"id": "a", "properties": {"area": 0, "AREA": 4}},
    {"id": "a", "properties": {"area": 0}},
    {"id": "a", "properties": {"area": [1]}},
    {"id": "a", "properties": {"country": "IT", "province": "Matera"}},
    {"id": "a", "properties": {"COUNTRY": "IT", "PROVINCE": "Matera"}},
    {"id": "a", "properties": {"country": "", "COUNTRY": "PT", "province": None}},
    {"id": "a", "properties": {}},
    {"id": "a", "properties": None},
    {"id": "a"},
]


@pytest.mark.parametrize("feature", FEATURES)
def test_perimeter_attributes_reads_what_the_sync_job_read(feature: dict[str, Any]) -> None:
    theirs = sync_job._parse_feature({**feature, "geometry": GEOMETRY})
    ours = perimeter_attributes(feature)
    assert theirs is not None
    assert (ours.id, ours.fire_date, ours.area_ha, ours.country, ours.province) == (
        theirs.id,
        theirs.fire_date,
        theirs.area_ha,
        theirs.country,
        theirs.province,
    )


@pytest.mark.parametrize("feature", [{"properties": {}}, {}, {"properties": {"fire_id": "9"}}])
def test_a_feature_the_sync_job_skipped_for_no_id_has_no_id(feature: dict[str, Any]) -> None:
    assert sync_job._parse_feature({**feature, "geometry": GEOMETRY}) is None
    assert perimeter_attributes(feature).id is None


def test_the_wfs_fixture_reads_the_same() -> None:
    import json

    for feature in json.loads((FIXTURES / "perimeters.geojson").read_bytes())["features"]:
        theirs = sync_job._parse_feature(feature)
        ours = perimeter_attributes(feature)
        assert theirs is not None
        assert (ours.id, ours.fire_date, ours.area_ha) == (
            theirs.id,
            theirs.fire_date,
            theirs.area_ha,
        )


def bulk_zip(tmp_path: Path, crs: str) -> bytes:
    frame = gpd.GeoDataFrame(
        {
            "id": ["A", "B", "C"],
            "firedate": ["2024-07-15", "2024-08-15", None],
            "FIREDATE2": [date(2024, 7, 15), date(2024, 8, 15), None],
            "area_ha": [12.5, None, 3.0],
            "n": [1, 2, 3],
        },
        geometry=[square(15.0, 41.0), square(16.0, 41.0), square(16.5, 40.5)],
        crs="EPSG:4326",
    ).to_crs(crs)
    pyogrio.write_dataframe(frame, str(tmp_path / "perimeters.shp"), driver="ESRI Shapefile")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(tmp_path.glob("perimeters.*")):
            archive.write(path, arcname=f"effis/{path.name}")
    return buffer.getvalue()


@pytest.mark.parametrize("crs", ["EPSG:4326", "EPSG:32633", "EPSG:3035"])
def test_read_shapefile_zip_returns_the_same_features(tmp_path: Path, crs: str) -> None:
    payload = bulk_zip(tmp_path, crs)
    assert read_shapefile_zip(payload) == fire_client._features_from_shapefile_zip(payload)


@pytest.mark.parametrize("name", ["../evil.shp", "readme.txt"])
def test_read_shapefile_zip_refuses_the_same_archives(name: str) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(name, b"x")
    with pytest.raises(ValueError) as theirs:
        fire_client._features_from_shapefile_zip(buffer.getvalue())
    with pytest.raises(ValueError) as ours:
        read_shapefile_zip(buffer.getvalue())
    assert str(ours.value) == str(theirs.value)


def bulk_feature(props: dict[str, Any] | None, west: float = 15.0) -> dict[str, Any]:
    return {"type": "Feature", "properties": props, "geometry": dict(mapping(square(west, 41.0)))}


BULK_FEATURES: list[dict[str, Any]] = [
    bulk_feature({"firedate": "2024-07-31"}),
    bulk_feature({"firedate": "2024-08-01"}, west=16.0),
    bulk_feature({"firedate": "2024-08-31T10:00:00Z"}),
    bulk_feature({"firedate": "2024-09-01"}, west=16.0),
    bulk_feature({"date": "2024-08-15"}),
    bulk_feature({"firedate": "", "date": "2024-08-15"}, west=16.0),
    bulk_feature({"firedate": date(2024, 8, 15)}),
    bulk_feature({"firedate": "soon", "date": "2024-08-15"}),
    bulk_feature({"FIREDATE": "2024-08-15"}),
    bulk_feature({"initialdate": "2024-08-15"}),
    bulk_feature({}),
    bulk_feature(None, west=16.0),
    {"type": "Feature", "properties": {"firedate": "2024-08-15"}, "geometry": {"type": "Point"}},
]
ONLY_HERE = {"FIREDATE", "initialdate"}
BBOXES = [None, (15.05, 41.05, 15.06, 41.06), (14.0, 40.0, 17.0, 42.0), (0.0, 0.0, 1.0, 1.0)]
STARTS = [None, date(2024, 8, 1), date(2025, 1, 1)]
ENDS = [None, date(2024, 8, 31), date(2023, 1, 1)]


@pytest.mark.parametrize(("bbox", "start", "end"), list(product(BBOXES, STARTS, ENDS)))
def test_filter_features_keeps_the_same_features(
    bbox: tuple[float, float, float, float] | None, start: date | None, end: date | None
) -> None:
    # The last feature has a geometry Limen crashes on under a bbox and no
    # date bound that drops it first; there the library drops it instead.
    # Since 0.2.1 the library also reads `FIREDATE` and `initialdate`, which
    # Limen dropped under a date bound: those two rows are no longer parity.
    features = [f for f in BULK_FEATURES if not ONLY_HERE & set(f["properties"] or {})]
    features = features if bbox is None else features[:-1]
    theirs = fire_client._filter_features(features, bbox=bbox, start=start, end=end)
    assert filter_features(features, bbox=bbox, start=start, end=end) == theirs


POINTS = [(16.5, 40.5), (16.75, 40.5), (17.0, 40.25), (15.0, 41.0)]
DAYS = [date(2026, 9, 1), date(2026, 9, 2), date(2026, 9, 3)]


def effis_samples(day: date, component: Any) -> dict[tuple[float, float], float] | None:
    """A fixed stand-in for the WMS: land, a sea pixel, a missing day, a missing FFMC."""
    if day == DAYS[2]:
        return None
    if day == DAYS[1] and component == "ffmc":
        return None
    base = float(COMPONENTS.index(component) + day.day)
    return {
        POINTS[0]: base + 10.0,
        POINTS[1]: 0.0,  # the sea: zero in every component
        POINTS[2]: 0.0 if component == "fwi" else base,  # a real zero FWI on land
    }


def test_fwi_chain_gives_what_the_comparison_read_from_effis(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake(
        giorno: date, nodi: list[tuple[float, float]], componente: str = "fwi"
    ) -> dict[tuple[float, float], float] | None:
        return effis_samples(giorno, componente)

    monkeypatch.setattr(fwi_confronto, "fwi_ufficiale", fake)
    nostri = [
        GiornoCatena(lon=lon, lat=lat, day=day, chain_days=120, componenti={"fwi": 1.0})
        for day in DAYS
        for lon, lat in POINTS
    ]
    theirs = asyncio.run(fwi_confronto._effis(nostri))

    ours = {
        (point, day): chain
        for day in DAYS
        for point, chain in fwi_chain({c: effis_samples(day, c) for c in COMPONENTS}).items()
    }
    assert ours == theirs
    assert set(ours) == {(POINTS[0], DAYS[0]), (POINTS[2], DAYS[0])}


def test_a_truncated_tiff_degrades_in_limen_and_is_an_effis_error_here(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    truncated = (FIXTURES / "fwi_2026-11-01.tif").read_bytes()[:200]

    class Response:
        headers = {"content-type": "image/tiff"}  # noqa: RUF012
        content = truncated

    async def fake(*args: Any, **kwargs: Any) -> Response:
        return Response()

    monkeypatch.setattr(fwi_wms, "fetch_with_retry", fake)
    assert asyncio.run(fwi_wms.fwi_ufficiale(DAYS[0], POINTS)) is None
    with pytest.raises(EffisError):
        sample_fwi(check_tiff("image/tiff", truncated), POINTS)
