"""Bulk shapefile archives: reading the ZIP and filtering locally."""

from __future__ import annotations

import io
import json
import zipfile
from datetime import date
from pathlib import Path
from typing import Any

import geopandas as gpd
import pyogrio
import pytest
from shapely.geometry import Polygon

from effis_client import BULK_DATE_FIELDS, filter_features, read_shapefile_zip


def square(west: float, south: float, size: float = 0.1) -> Polygon:
    return Polygon(
        [
            (west, south),
            (west + size, south),
            (west + size, south + size),
            (west, south + size),
        ]
    )


def feature(day: Any = None, *, west: float = 15.0, field: str = "firedate") -> dict[str, Any]:
    geometry: dict[str, Any] = json.loads(json.dumps(square(west, 41.0).__geo_interface__))
    return {"type": "Feature", "properties": {field: day}, "geometry": geometry}


def shapefile_zip(tmp_path: Path, *, crs: str | None = "EPSG:4326", prefix: str = "") -> bytes:
    frame = gpd.GeoDataFrame(
        {"id": ["A", "B"], "firedate": ["2024-07-15", "2024-08-15"], "area_ha": [12.5, None]},
        geometry=[square(15.0, 41.0), square(16.0, 41.0)],
        crs="EPSG:4326",
    )
    if crs != "EPSG:4326":
        frame = frame.to_crs(crs) if crs else frame.set_crs(None, allow_override=True)
    pyogrio.write_dataframe(frame, str(tmp_path / "perimeters.shp"), driver="ESRI Shapefile")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(tmp_path.glob("perimeters.*")):
            archive.write(path, arcname=f"{prefix}{path.name}")
    return buffer.getvalue()


def test_a_zipped_shapefile_becomes_geojson_features(tmp_path: Path) -> None:
    features = read_shapefile_zip(shapefile_zip(tmp_path, prefix="effis/2024/"))
    assert [f["properties"]["id"] for f in features] == ["A", "B"]
    assert features[0]["type"] == "Feature"
    assert features[0]["geometry"]["type"] == "Polygon"
    assert features[0]["properties"]["firedate"] == "2024-07-15"
    assert features[1]["properties"]["area_ha"] is None


def test_another_crs_is_reprojected_to_lon_lat(tmp_path: Path) -> None:
    features = read_shapefile_zip(shapefile_zip(tmp_path, crs="EPSG:32633"))
    lon, lat = features[0]["geometry"]["coordinates"][0][0]
    assert (lon, lat) == pytest.approx((15.0, 41.0), abs=1e-6)


def test_a_missing_crs_is_taken_as_lon_lat(tmp_path: Path) -> None:
    features = read_shapefile_zip(shapefile_zip(tmp_path, crs=None))
    lon, lat = features[0]["geometry"]["coordinates"][0][0]
    assert (lon, lat) == pytest.approx((15.0, 41.0))


def test_an_entry_escaping_the_archive_is_refused() -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("../evil.shp", b"x")
    with pytest.raises(ValueError, match="path-traversal"):
        read_shapefile_zip(buffer.getvalue())


def test_an_archive_without_a_shapefile_is_an_error() -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("readme.txt", b"nothing here")
    with pytest.raises(ValueError, match=r"no \.shp"):
        read_shapefile_zip(buffer.getvalue())


def test_bytes_that_are_not_a_zip_are_an_error() -> None:
    with pytest.raises(zipfile.BadZipFile):
        read_shapefile_zip(b"<html>503</html>")


def test_the_window_is_inclusive() -> None:
    features = [
        feature(d) for d in ("2024-07-31", "2024-08-01", "2024-08-31T10:00:00", "2024-09-01")
    ]
    kept = filter_features(features, start=date(2024, 8, 1), end=date(2024, 8, 31))
    assert kept == features[1:3]


def test_one_bound_is_enough() -> None:
    features = [feature("2024-07-15"), feature("2024-08-15")]
    assert filter_features(features, start=date(2024, 8, 1)) == features[1:]
    assert filter_features(features, end=date(2024, 8, 1)) == features[:1]


def test_an_undated_feature_is_dropped_only_under_a_date_bound() -> None:
    undated = [feature(None), feature("soon"), {"type": "Feature", "properties": None}]
    assert filter_features(undated, start=date(2024, 1, 1)) == []
    assert filter_features(undated) == undated


def test_the_day_is_read_from_the_bulk_fields_in_order() -> None:
    assert BULK_DATE_FIELDS == ("firedate", "date")
    by_date = feature("2024-08-15", field="date")
    a_date = feature(date(2024, 8, 15))
    upper = feature("2024-08-15", field="FIREDATE")
    start, end = date(2024, 8, 1), date(2024, 8, 31)
    assert filter_features([by_date, a_date, upper], start=start, end=end) == [by_date, a_date]
    assert filter_features([upper], start=start, end=end, date_fields=("FIREDATE",)) == [upper]


def test_the_bbox_keeps_what_it_intersects() -> None:
    inside, outside = feature(west=15.0), feature(west=16.0)
    assert filter_features([inside, outside], bbox=(15.05, 41.05, 15.06, 41.06)) == [inside]


def test_a_feature_without_a_usable_geometry_is_outside_any_bbox() -> None:
    broken: list[dict[str, Any]] = [
        {"type": "Feature", "properties": {}},
        {"type": "Feature", "properties": {}, "geometry": {"type": "Polygon"}},
        {"type": "Feature", "properties": {}, "geometry": {"type": "Blob", "coordinates": []}},
    ]
    assert filter_features(broken, bbox=(0.0, 0.0, 90.0, 90.0)) == []
    assert filter_features(broken) == broken
