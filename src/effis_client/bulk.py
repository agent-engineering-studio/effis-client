"""Burnt-area perimeters from an EFFIS bulk shapefile archive.

EFFIS also hands out whole archives of perimeters as a zipped shapefile
(the annual / "all years" downloads). One download filtered locally
replaces dozens of WFS calls over a long window, and works when the WFS
does not.

The archives name the start day differently from the WFS layer, and from
each other. Checked on the two the service hands out as ``SHAPEZIP``
(2026-11-28): ``ms:modis.ba.poly`` on ``/effis`` writes ``FIREDATE``, in
capitals; ``nrt.ba.poly`` on ``/gwis`` writes ``initialdat``, because the
DBF format cuts a column name at ten characters. So the date column is
matched without regard to case, and the cut name is one of the known ones.

The window is stricter than :func:`effis_client.parse_perimeters`: a feature
with no readable date is **dropped** when a date bound is given -- an archive
of every year cannot vouch for an undated row the way a recent-fires layer
can.

Needs the ``bulk`` extra (``pip install effis-client[bulk]``).
"""

from __future__ import annotations

import io
import json
import shutil
import tempfile
import zipfile
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

from limen_common.geo import BBox

#: A box (west, south, east, north) in EPSG:4326 degrees: the one of
#: ``limen_common.geo`` since 0.5.0, or a plain 4-tuple.
BoxLike = BBox | tuple[float, float, float, float]

#: Properties that carry the start day in the bulk archives, in order,
#: matched without regard to case. ``initialdat`` is ``initialdate`` cut at
#: the ten characters of a DBF column name.
BULK_DATE_FIELDS: tuple[str, ...] = ("firedate", "date", "initialdate", "initialdat")


def read_shapefile_zip(payload: bytes) -> list[dict[str, Any]]:
    """The features of a zipped shapefile, as GeoJSON dicts in EPSG:4326.

    Same shape as the features of :func:`effis_client.parse_perimeters`, so
    one parser serves both paths. The first ``.shp`` in the archive (by
    path) is read; a missing CRS is taken as EPSG:4326, any other is
    reprojected.

    Raises ``ValueError`` for an archive with no ``.shp`` or with an entry
    that would be written outside the extraction directory, and
    ``zipfile.BadZipFile`` when the bytes are not a ZIP.
    """
    from pyogrio import read_dataframe

    with tempfile.TemporaryDirectory(prefix="effis-bulk-") as workdir:
        wd = Path(workdir)
        base = wd.resolve()
        with zipfile.ZipFile(io.BytesIO(payload)) as zf:
            for info in zf.infolist():
                if not info.filename or info.filename.endswith("/"):
                    continue
                target = (wd / info.filename).resolve()
                if not target.is_relative_to(base):
                    raise ValueError(
                        f"refusing path-traversal entry in EFFIS bulk: {info.filename!r}"
                    )
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst)

        shapefiles = sorted(wd.rglob("*.shp"))
        if not shapefiles:
            raise ValueError("EFFIS bulk archive contains no .shp file")
        gdf = read_dataframe(shapefiles[0])
    if gdf.crs is None:
        gdf = gdf.set_crs("EPSG:4326")
    elif gdf.crs.to_epsg() != 4326:
        gdf = gdf.to_crs("EPSG:4326")
    features: list[dict[str, Any]] = json.loads(gdf.to_json())["features"]
    return features


def filter_features(
    features: Sequence[dict[str, Any]],
    *,
    bbox: BoxLike | None = None,
    start: date | None = None,
    end: date | None = None,
    date_fields: Sequence[str] = BULK_DATE_FIELDS,
) -> list[dict[str, Any]]:
    """Keep the features started in ``[start, end]`` that intersect ``bbox``.

    Every bound is optional; with none, everything is kept. With a date
    bound, a feature with no readable date is dropped. With a bbox, a
    feature with no usable geometry is dropped. The day is read from the
    first of ``date_fields`` that is set, whatever the case of the column
    (``FIREDATE`` is ``firedate``).
    """
    bbox_geom = None
    if bbox is not None:
        from shapely.geometry import box

        bbox_geom = box(*bbox)
    out: list[dict[str, Any]] = []
    for feature in features:
        if start is not None or end is not None:
            when = _bulk_date(feature, date_fields)
            if when is None:
                continue
            if start is not None and when < start:
                continue
            if end is not None and when > end:
                continue
        if bbox_geom is not None and not _intersects(feature, bbox_geom):
            continue
        out.append(feature)
    return out


def _bulk_date(feature: dict[str, Any], fields: Sequence[str]) -> date | None:
    props = feature.get("properties") or {}
    by_lower_name = {str(name).lower(): value for name, value in props.items()}
    raw: Any = None
    for key in fields:
        raw = by_lower_name.get(key.lower())
        if raw:
            break
    if raw is None:
        return None
    if isinstance(raw, date):
        return raw
    try:
        return date.fromisoformat(str(raw)[:10])
    except ValueError:
        return None


def _intersects(feature: dict[str, Any], bbox_geom: Any) -> bool:
    from shapely.errors import ShapelyError
    from shapely.geometry import shape

    try:
        geom = shape(feature.get("geometry") or {})
    except (ValueError, TypeError, AttributeError, KeyError, ShapelyError):
        return False
    return bool(geom.intersects(bbox_geom))
