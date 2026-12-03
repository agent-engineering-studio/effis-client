"""Burnt-area perimeters from the EFFIS WFS.

The endpoint is **MapServer**, not GeoServer, and that shapes every choice
below. Verified against the live service:

* the base path is ``/gwis``, not ``/gwis/ows`` -- the latter hangs;
* the layer is ``nrt.ba.poly``. A layer that does not exist makes MapServer
  close the connection mid-response, which surfaces as a transport error
  rather than a 404;
* ``CQL_FILTER`` is a GeoServer vendor parameter. MapServer ignores it, so a
  date range expressed that way silently filters nothing;
* ``bbox`` and ``filter`` are mutually exclusive in WFS (and combining them
  kills the connection), so the bbox goes on the wire and the dates are
  applied locally. Cheap in practice: one Italian region's whole history is
  a single response -- Basilicata is 515 perimeters across 2012-2026, 305 KB;
* parameter names are lowercase: MapServer's WFS 1.1.0 does not accept the
  camelCase spellings GeoServer tolerates.

Two layers, two questions
-------------------------

The same MapServer serves burnt areas twice, and they are not the same data.
Measured on one box (Basilicata and its surroundings, 15.3-16.9 E,
39.9-41.2 N) on 2026-11-28:

* ``nrt.ba.poly`` at ``/gwis`` (:data:`LAYER`, the default): 933 perimeters
  from 2012, the smallest of 73 ha, median 207 ha. Five properties: an id,
  two dates, the area. **How much burnt, and since when** -- the long series
  of the larger fires.
* ``ms:modis.ba.poly`` at ``/effis`` (:data:`MODIS_LAYER`,
  :data:`EFFIS_WFS_URL`): 843 perimeters from 2016, median 22 ha, 499 of
  them under 30 ha. It names the **municipality** and the province, says
  what **land cover** burnt and how much of it was Natura 2000, and when the
  row was last revised. **Where, and what burnt** -- but it is a record that
  changes: the last update follows the fire by a median of 5 days and by 534
  days at the 90th percentile, because past seasons are reprocessed.

They do not count the same fires, and a number must say which layer it
comes from. On the same box in 2026: 158 perimeters and 50,277 ha in
``nrt.ba.poly``, 203 perimeters and 15,488 ha in ``ms:modis.ba.poly``. Only
62 of the 203 touch a perimeter of the other layer that started within five
days, and 99 of the 158 touch none at all, one of them of 882 ha. Where both
map a fire they rarely agree on its size (3,455 ha against 4,271 for the
largest).

The larger total is not more fire. ``nrt.ba.poly`` lists heat that is not
burnt vegetation: on the summit of Etna (14.90-15.10 E, 37.68-37.82 N) it
has 255 perimeters from 2012 to 2026, 135,917 ha in all, the largest of
8,924 ha on 16 February 2021, in the middle of winter and of an eruption;
``ms:modis.ba.poly`` has 6 fires there, on the wooded slopes. The same on
Stromboli (18 perimeters against 3). Over Italy in 2026, 635 perimeters of
``nrt.ba.poly`` in the South and Sardinia (187,029 ha) touch no perimeter of
the other layer. In the other direction the richer layer has 1,501 fires
that ``nrt.ba.poly`` lacks, but they are small: median 8 ha.

So for "how much vegetation burnt, and where" read :data:`MODIS_LAYER`.
``nrt.ba.poly`` stays the default of :func:`fetch_perimeters` because it is
what the library always read, and it is the only one that reaches back to
2012; use it knowing that it counts lava. Nobody at EFFIS confirmed how it
is built: this is what its rows show.

:func:`fetch_perimeters` reads either (``url=``, ``layer=``), and
:func:`perimeter_attributes` reads the properties of both.

Asking by name instead of by box
--------------------------------

``bbox`` and ``filter`` cannot go together, but ``filter`` alone works: an
OGC filter of equalities on the properties of ``ms:modis.ba.poly`` is applied
by the server (verified 2026-11-28: ``COMMUNE = Matera`` answers its 5 fires
in about a second, ``id = 740998`` one fire in 0.4 s).
:func:`fetch_where` sends it. The comparison is exact and case-sensitive
("Matera", not "matera"), and a literal with ``<`` or ``&`` left unescaped is
a 502: the values are escaped here.

Paging
------

The server stops at ``maxfeatures``, and the date window is applied here,
after it: a cut answer would drop fires inside the window without a word.
:func:`fetch_perimeters` and :func:`fetch_where` therefore page with
``startindex`` until a page comes back **empty**, not merely short.
Measured on 2026-12-03: ``nrt.ba.poly`` pages cleanly (20, 20, ... 4, 0),
but ``ms:modis.ba.poly`` returns short and overlapping pages (16, 16, 19,
20, ... for pages of 20; 87, 83, 1 for pages of 100, 171 rows for 169
fires), so a short page is no proof of the end and the pages are merged by
id. With the default page of 5,000 an ordinary region is one page and one
empty page: two requests. After ``max_pages`` pages that all added
something, the result says ``truncated=True``.

No credentials are needed.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING, Any
from xml.sax.saxutils import escape

from limen_common.geo import BBox

from effis_client.errors import EffisError, describe

if TYPE_CHECKING:
    import httpx
    from limen_common.http import RetryPolicy

WFS_URL = "https://maps.effis.emergency.copernicus.eu/gwis"
LAYER = "nrt.ba.poly"

#: The other endpoint of the same server, and its richer burnt-area layer:
#: municipality, land cover burnt, last revision. See the module docstring.
EFFIS_WFS_URL = "https://maps.effis.emergency.copernicus.eu/effis"
MODIS_LAYER = "ms:modis.ba.poly"
#: The year of the oldest fire of :data:`MODIS_LAYER` (measured on 2026-11-28
#: over Basilicata, Apulia and Sardinia): before it, no fire means no data.
MODIS_FIRST_YEAR = 2016

#: The land-cover columns of :data:`MODIS_LAYER`, and what each one means:
#: the share of the burnt area, in percent.
LAND_COVER_FIELDS: dict[str, str] = {
    "BROADLEA": "broadleaved_forest",
    "CONIFER": "coniferous_forest",
    "MIXED": "mixed_forest",
    "SCLEROPH": "sclerophyllous",
    "TRANSIT": "transitional",
    "OTHERNATLC": "other_natural",
    "AGRIAREAS": "agriculture",
    "ARTIFSURF": "artificial",
    "OTHERLC": "other",
}

#: The page size: what the server is asked for at a time. Above the largest
#: single-region history measured, so a region is usually one page.
DEFAULT_MAX_FEATURES = 5000

#: How many pages :func:`fetch_perimeters` reads before it calls the result
#: cut (``truncated=True``): 100,000 perimeters with the default page.
DEFAULT_MAX_PAGES = 20

#: A box (west, south, east, north) in EPSG:4326 degrees. Since 0.5.0 the one
#: of ``limen_common.geo``; a plain 4-tuple is still accepted wherever a box
#: is taken (:data:`BoxLike`).
BoxLike = BBox | tuple[float, float, float, float]

# `initialdat` is `initialdate` in a shapefile: DBF cuts names at ten characters.
_DATE_FIELDS = ("initialdate", "initialdat", "firedate", "FIREDATE", "fire_date")
_ID_FIELDS = ("id", "OBJECTID")
# `area` on the WFS, already in hectares; `area_ha` on the bulk files.
_AREA_FIELDS = ("area", "area_ha", "AREA_HA", "AREA")


@dataclass(frozen=True, slots=True)
class Perimeters:
    """The perimeters in the requested window, and how many came back in all.

    ``fetched`` counts the distinct perimeters read, before the date window.
    ``truncated`` is true when the set read may be partial: for one page
    (:func:`parse_perimeters`) when it holds the whole cap; for a paged read
    (:func:`fetch_perimeters`) when ``max_pages`` pages all added perimeters
    and no empty page came. The local date filter then worked on a partial
    set, and a gap would read as "no fires that season": shrink the bbox or
    raise ``max_pages``. ``pages`` is how many pages were asked for.
    """

    features: list[dict[str, Any]]
    fetched: int
    truncated: bool
    pages: int = 1


@dataclass(frozen=True, slots=True)
class PerimeterAttributes:
    """What a perimeter says about itself, read from whichever field carries it.

    The WFS layer and the bulk shapefiles name the same things differently
    (``initialdate`` / ``FIREDATE``, ``area`` / ``AREA_HA``...). Every field
    is ``None`` when the feature does not carry it or carries it unreadable.
    """

    id: str | None
    fire_date: date | None
    #: Burnt area in hectares, as EFFIS states it (not recomputed).
    area_ha: float | None
    country: str | None
    province: str | None
    #: The municipality EFFIS assigns the fire to (``COMMUNE``): one name,
    #: even when the perimeter crosses a border. Only on :data:`MODIS_LAYER`.
    municipality: str | None = None
    #: The last day the fire was seen burning.
    final_date: date | None = None
    #: The day EFFIS last revised the row: a perimeter can still change.
    last_update: date | None = None
    #: Percent of the burnt area per land cover, by the names of
    #: :data:`LAND_COVER_FIELDS`; empty when the layer does not say.
    land_cover: dict[str, float] = field(default_factory=dict)
    #: Percent of the burnt area inside Natura 2000 sites.
    natura2000_pct: float | None = None


@dataclass(frozen=True, slots=True)
class YearTotal:
    """The fires of one year: how many, and how many hectares in all."""

    fires: int
    area_ha: float


def perimeters_params(
    bbox: BoxLike,
    *,
    layer: str = LAYER,
    max_features: int = DEFAULT_MAX_FEATURES,
) -> dict[str, str]:
    """Query parameters of the WFS GetFeature request for ``bbox``.

    The box is checked (:meth:`limen_common.geo.BBox.of`): a side out of
    range or upside down raises ``ValueError`` before anything is sent.
    """
    west, south, east, north = BBox.of(*bbox)
    return {
        "service": "WFS",
        "version": "1.1.0",
        "request": "GetFeature",
        "typename": layer,
        "outputformat": "geojson",
        "srsname": "EPSG:4326",
        "bbox": f"{west},{south},{east},{north}",
        "maxfeatures": str(max_features),
    }


def where_params(
    equals: Mapping[str, str],
    *,
    layer: str = MODIS_LAYER,
    max_features: int = DEFAULT_MAX_FEATURES,
) -> dict[str, str]:
    """Query parameters of a GetFeature request filtered by property values.

    ``equals`` maps property names to the value each must have, all of them
    (``{"COMMUNE": "Matera", "COUNTRY": "IT"}``). No bbox goes with it.
    """
    if not equals:
        raise ValueError("a filter needs at least one property")
    tests = "".join(
        f"<PropertyIsEqualTo><PropertyName>{escape(name)}</PropertyName>"
        f"<Literal>{escape(value)}</Literal></PropertyIsEqualTo>"
        for name, value in equals.items()
    )
    return {
        "service": "WFS",
        "version": "1.1.0",
        "request": "GetFeature",
        "typename": layer,
        "outputformat": "geojson",
        "srsname": "EPSG:4326",
        "filter": f"<Filter>{f'<And>{tests}</And>' if len(equals) > 1 else tests}</Filter>",
        "maxfeatures": str(max_features),
    }


def feature_date(feature: dict[str, Any]) -> date | None:
    """The day a fire started, from whichever field the layer carries."""
    props = feature.get("properties") or {}
    if not isinstance(props, dict):
        return None
    for key in _DATE_FIELDS:
        raw = props.get(key)
        if raw:
            try:
                return date.fromisoformat(str(raw)[:10])
            except ValueError:
                return None
    return None


def perimeter_attributes(feature: dict[str, Any]) -> PerimeterAttributes:
    """Identifier, start day, area, country and province of one perimeter.

    The id is the feature's own, else the ``id`` or ``OBJECTID`` property.
    The area arrives as a string on the WFS; an unreadable one is ``None``,
    like an unreadable date. The geometry is not touched.
    """
    props = feature.get("properties") or {}
    if not isinstance(props, dict):
        props = {}
    raw_id = _first(feature.get("id"), *(props.get(key) for key in _ID_FIELDS))
    raw_area = _first(*(props.get(key) for key in _AREA_FIELDS))
    area: float | None = None
    if raw_area is not None:
        try:
            area = float(raw_area)
        except (TypeError, ValueError):
            area = None
    return PerimeterAttributes(
        id=None if raw_id is None else str(raw_id),
        fire_date=feature_date(feature),
        area_ha=area,
        country=_text(props.get("country") or props.get("COUNTRY")),
        province=_text(props.get("province") or props.get("PROVINCE")),
        municipality=_text(props.get("COMMUNE") or props.get("commune")),
        final_date=_day(props.get("finaldate") or props.get("FINALDATE")),
        last_update=_day(props.get("LASTUPDATE") or props.get("lastupdate")),
        land_cover={
            name: share
            for column, name in LAND_COVER_FIELDS.items()
            if (share := _number(props.get(column))) is not None
        },
        natura2000_pct=_number(props.get("PERCNA2K")),
    )


def burnt_by_year(features: Iterable[dict[str, Any]]) -> dict[int, YearTotal]:
    """Fires and hectares per year of start, oldest first.

    The hectares are the ones EFFIS states. A feature with no readable date
    is left out; one with no readable area counts as a fire of 0 ha. Years
    with no fire are not in the result: absent is not zero when the layer
    does not reach that far back.
    """
    fires: dict[int, int] = {}
    hectares: dict[int, float] = {}
    for feature in features:
        attributes = perimeter_attributes(feature)
        if attributes.fire_date is None:
            continue
        year = attributes.fire_date.year
        fires[year] = fires.get(year, 0) + 1
        hectares[year] = hectares.get(year, 0.0) + (attributes.area_ha or 0.0)
    return {year: YearTotal(fires[year], hectares[year]) for year in sorted(fires)}


def in_municipality(features: Iterable[dict[str, Any]], name: str) -> list[dict[str, Any]]:
    """The features EFFIS assigns to the municipality ``name``.

    The name is compared without regard to case and surrounding spaces, and
    exactly otherwise ("Gioia del Colle", not "Gioia"). Only
    :data:`MODIS_LAYER` names a municipality: on ``nrt.ba.poly`` the result
    is empty.
    """
    wanted = name.strip().casefold()
    return [
        feature
        for feature in features
        if (perimeter_attributes(feature).municipality or "").strip().casefold() == wanted
    ]


def parse_perimeters(
    content: bytes | str,
    *,
    start: date,
    end: date,
    max_features: int = DEFAULT_MAX_FEATURES,
) -> Perimeters:
    """Parse a GetFeature response and keep the fires started in ``[start, end]``.

    A feature with no readable date is **kept**: dropping it would lose a
    perimeter that is still real. An empty body is an empty result.

    Raises :class:`EffisError` when the body is not a GeoJSON
    FeatureCollection -- MapServer answers 200 with an XML exception report.
    """
    features = page_features(content)
    in_window = [f for f in features if _within(f, start, end)]
    return Perimeters(
        features=in_window,
        fetched=len(features),
        truncated=len(features) >= max_features,
    )


def page_features(content: bytes | str) -> list[dict[str, Any]]:
    """The features of one GetFeature answer, unfiltered; ``[]`` for an empty body.

    Raises :class:`EffisError` when the body is not a GeoJSON FeatureCollection.
    """
    if not content:
        return []
    try:
        payload = json.loads(content)
    except ValueError as exc:
        raise EffisError(f"EFFIS WFS did not return GeoJSON: {describe(content)}") from exc
    features = (payload.get("features") or []) if isinstance(payload, dict) else None
    if not isinstance(features, list) or not all(_is_feature(f) for f in features):
        raise EffisError(f"EFFIS WFS did not return a FeatureCollection: {describe(content)}")
    return features


async def read_pages(
    get: Callable[[dict[str, str]], Awaitable[bytes]],
    params: Mapping[str, str],
    *,
    start: date,
    end: date,
    max_features: int = DEFAULT_MAX_FEATURES,
    max_pages: int = DEFAULT_MAX_PAGES,
) -> Perimeters:
    """Every page of a GetFeature request, merged, then the window ``[start, end]``.

    ``get`` sends one request and returns its body (``b""`` for no
    content): the caller owns the client, the retries and the count.
    Pages of ``max_features`` are asked for with ``startindex`` until one
    is empty or adds no perimeter not seen before; the pages of the richer
    layer overlap, so a perimeter is kept once, by its id (or its whole
    content when it has none). After ``max_pages`` pages that all added
    something the result is ``truncated``.
    """
    if max_features < 1 or max_pages < 1:
        raise ValueError("max_features and max_pages are from 1 up")
    seen: dict[str, dict[str, Any]] = {}
    pages = 0
    truncated = True
    while pages < max_pages:
        body = await get(dict(params) | {"startindex": str(pages * max_features)})
        pages += 1
        new = 0
        for feature in page_features(body):
            key = _key(feature)
            if key not in seen:
                seen[key] = feature
                new += 1
        if new == 0:
            truncated = False
            break
    features = list(seen.values())
    return Perimeters(
        features=[f for f in features if _within(f, start, end)],
        fetched=len(features),
        truncated=truncated,
        pages=pages,
    )


async def fetch_perimeters(
    client: httpx.AsyncClient,
    bbox: BoxLike,
    *,
    start: date,
    end: date,
    url: str = WFS_URL,
    layer: str = LAYER,
    max_features: int = DEFAULT_MAX_FEATURES,
    max_pages: int = DEFAULT_MAX_PAGES,
    retry: RetryPolicy | None = None,
) -> Perimeters:
    """Fetch the burnt-area perimeters intersecting ``bbox``, started in ``[start, end]``.

    Every page is read (see "Paging" in the module): at least two requests,
    the last one empty. ``max_features`` is the page size.

    ``retry`` applies a ``limen_common.http.RetryPolicy`` to each request
    (429 and 5xx, transport errors); without it each request is sent once
    and retries are the caller's, through ``client``. Network and HTTP
    errors that remain propagate (``httpx.HTTPError``).
    """
    return await read_pages(
        _getter(client, url, retry),
        perimeters_params(bbox, layer=layer, max_features=max_features),
        start=start,
        end=end,
        max_features=max_features,
        max_pages=max_pages,
    )


async def fetch_where(
    client: httpx.AsyncClient,
    equals: Mapping[str, str],
    *,
    start: date = date.min,
    end: date = date.max,
    url: str = EFFIS_WFS_URL,
    layer: str = MODIS_LAYER,
    max_features: int = DEFAULT_MAX_FEATURES,
    max_pages: int = DEFAULT_MAX_PAGES,
    retry: RetryPolicy | None = None,
) -> Perimeters:
    """Fetch the perimeters whose properties have the values of ``equals``.

    For the richer layer: ``{"COMMUNE": "Matera"}`` is every fire EFFIS
    assigns to Matera, ``{"id": "740998"}`` one fire. The comparison is
    exact and case-sensitive. An empty result is not an error: no fire is
    listed, or the name is written differently. Paged and retried as
    :func:`fetch_perimeters`.
    """
    return await read_pages(
        _getter(client, url, retry),
        where_params(equals, layer=layer, max_features=max_features),
        start=start,
        end=end,
        max_features=max_features,
        max_pages=max_pages,
    )


def _getter(
    client: httpx.AsyncClient, url: str, retry: RetryPolicy | None
) -> Callable[[dict[str, str]], Awaitable[bytes]]:
    async def get(params: dict[str, str]) -> bytes:
        if retry is None:
            response = await client.get(url, params=params)
        else:
            from limen_common.http import send

            response = await send(client, "GET", url, policy=retry, params=params)
        response.raise_for_status()
        return b"" if response.status_code == 204 else response.content

    return get


def _key(feature: dict[str, Any]) -> str:
    """What tells two perimeters apart across pages: the id, else the whole feature."""
    found = perimeter_attributes(feature).id
    if found is not None:
        return f"id:{found}"
    return "json:" + json.dumps(feature, sort_keys=True, default=str)


def _first(*values: Any) -> Any:
    """The first truthy value, else the last one: an ``or`` chain."""
    chosen: Any = None
    for chosen in values:
        if chosen:
            break
    return chosen


def _text(value: Any) -> str | None:
    return str(value) if value else None


def _day(value: Any) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _number(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _is_feature(feature: Any) -> bool:
    return isinstance(feature, dict) and isinstance(feature.get("properties") or {}, dict)


def _within(feature: dict[str, Any], start: date, end: date) -> bool:
    when = feature_date(feature)
    return when is None or start <= when <= end
