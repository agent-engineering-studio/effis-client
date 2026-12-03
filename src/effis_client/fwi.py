"""The official EFFIS Fire Weather Index from its WMS, as numbers, not colours.

EFFIS publishes the FWI chain computed on Météo-France weather on the same
MapServer as the perimeters, but at ``/effis``, not ``/gwis``. Requested with
``FORMAT=image/tiff`` it returns a float32 GeoTIFF of raw values, which can
be sampled at any point.

Verified against the live service (2026-10-19, again 2026-11-02), and not
what the EFFIS documentation says:

* the layers are ``mf010.<component>`` (fwi, ffmc, dmc, dc, isi, bui); the
  ``ecmwf007.fwi`` of the EFFIS example answers ``LayerNotDefined``;
* ``TIME`` accepts past days, today and the next two; beyond that the
  answer is a 200 with a raster that is **all zeros** -- the absence of data,
  not a calm day. :func:`sample_fwi` returns ``None`` for it;
* the sea is zero on valid days too: a point on land reads its own pixel,
  and a single zero pixel stays a value;
* the sea is zero in **every** component, while an FFMC of exactly zero
  does not exist on land (it starts at 85 and never falls below a few
  units): :func:`fwi_chain` uses it to tell the mask from a value;
* the capabilities advertise ``TIME`` from 2018-01-01, but the rasters start
  on 2024-05-31 (:data:`FIRST_DAY`, found by bisection on 2026-11-28): an
  earlier day is the same all-zero raster as a day beyond the forecast;
* errors come back as HTTP 200 with an XML exception report;
* nothing in the answer says when the forecast was issued: no TIFF tag, no
  header, and the capabilities only give the last day of the outlook
  (``default`` of the ``time`` dimension, today + 2). :func:`forecast_issue`
  therefore infers the issue day from the day of the reading (see there).

The earliest backtest date
--------------------------

:data:`FIRST_DAY`, 2024-05-31, is the first day with a raster: a
verification of the official FWI (against fires, or by lead time) starts
there, whatever the capabilities advertise.

Public, no credentials, CC BY 4.0. Sampling needs the ``raster`` extra
(``pip install effis-client[raster]``).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from typing import TYPE_CHECKING, Literal

from limen_common.geo import BBox

from effis_client.errors import EffisError, describe

if TYPE_CHECKING:
    import httpx
    from limen_common.http import RetryPolicy

WMS_URL = "https://maps.effis.emergency.copernicus.eu/effis"
Component = Literal["fwi", "ffmc", "dmc", "dc", "isi", "bui"]
COMPONENTS: tuple[Component, ...] = ("fwi", "ffmc", "dmc", "dc", "isi", "bui")

#: The first day the ``mf010`` layers answer with data, measured on
#: 2026-11-28: the earliest date a backtest of the official FWI can use.
#: The service may move it: it is a note for people, and nothing in the
#: library refuses an earlier day.
FIRST_DAY = date(2024, 5, 31)

#: How many days after today the ``mf010`` layers carry: the Météo-France
#: forecast EFFIS uses reaches three days (today and the next two).
OUTLOOK_DAYS = 2

#: Pixel size of the requested raster, in degrees.
DEFAULT_STEP = 0.05

#: A box (west, south, east, north) in EPSG:4326 degrees: the one of
#: ``limen_common.geo`` since 0.5.0; a plain 4-tuple is still accepted.
BoxLike = BBox | tuple[float, float, float, float]
#: (lon, lat).
Point = tuple[float, float]


@dataclass(frozen=True, slots=True)
class Issue:
    """When the forecast behind the value of a day was issued, as far as it can be told."""

    #: The day of the run: the day itself for one already reached, the day
    #: of the reading for one still ahead.
    issued_on: date
    #: Days from the run to the day the value is for: 0, 1 or 2.
    lead_days: int


def forecast_issue(day: date, today: date) -> Issue:
    """The issue day and lead time of the value of ``day``, read on ``today``.

    The service keeps one value per day and replaces it with each new run,
    and says nothing of the run itself: a day still ahead is the run of
    ``today`` (lead ``day - today``); a day already reached is taken as the
    run of that day (lead 0). It is an inference from the reading, not a
    timestamp from EFFIS: two readings of the same future day on different
    days are two different forecasts. ``today`` is the caller's.
    """
    issued = min(day, today)
    return Issue(issued_on=issued, lead_days=(day - issued).days)


def fwi_params(
    day: date,
    bbox: BoxLike,
    *,
    component: Component = "fwi",
    step: float = DEFAULT_STEP,
) -> dict[str, str]:
    """Query parameters of the WMS GetMap request for one component and day.

    ``bbox`` is in the usual lon/lat order; WMS 1.3.0 with EPSG:4326 wants
    latitude first, and the swap happens here. The box is checked
    (:meth:`limen_common.geo.BBox.of`).
    """
    west, south, east, north = BBox.of(*bbox)
    return {
        "SERVICE": "WMS",
        "VERSION": "1.3.0",
        "REQUEST": "GetMap",
        "LAYERS": f"mf010.{component}",
        "STYLES": "",
        "CRS": "EPSG:4326",
        "BBOX": f"{south},{west},{north},{east}",
        "WIDTH": str(round((east - west) / step)),
        "HEIGHT": str(round((north - south) / step)),
        "FORMAT": "image/tiff",
        "TIME": day.isoformat(),
    }


def outlook_days(today: date) -> tuple[date, ...]:
    """The days the service has a forecast for: ``today`` and the next two.

    A day beyond them answers with an all-zero raster, which
    :func:`sample_fwi` reads as ``None``. ``today`` is the caller's: the
    library does not read the clock.
    """
    return tuple(today + timedelta(days=offset) for offset in range(OUTLOOK_DAYS + 1))


def sample_fwi(tiff: bytes, points: list[Point]) -> dict[Point, float] | None:
    """The pixel value under each point; ``None`` when the raster is all zeros.

    Points outside the raster, or on a non-finite pixel, are left out.

    Raises :class:`EffisError` when the bytes do not open as a raster: a
    body declared ``image/tiff`` but truncated passes :func:`check_tiff`
    and only breaks here.
    """
    import numpy as np
    from rasterio.errors import RasterioError
    from rasterio.io import MemoryFile

    try:
        with MemoryFile(tiff) as mem, mem.open() as raster:
            values = raster.read(1)
            if not np.any(values):
                return None
            height, width = raster.height, raster.width
            out: dict[Point, float] = {}
            for lon, lat in points:
                row, col = raster.index(lon, lat)
                if 0 <= row < height and 0 <= col < width:
                    v = float(values[row, col])
                    if np.isfinite(v):
                        out[(lon, lat)] = v
            return out
    except RasterioError as exc:
        raise EffisError(f"EFFIS WMS returned an unreadable GeoTIFF: {exc}") from exc


def fwi_chain(
    samples: Mapping[Component, Mapping[Point, float] | None],
) -> dict[Point, dict[Component, float]]:
    """Per-component samples of one day, regrouped by point, without the sea.

    ``samples`` maps each component to what :func:`sample_fwi` returned for
    it; a ``None`` (no data that day) contributes nothing. A point is kept
    only when its FFMC is above zero: EFFIS paints the sea as zero in every
    component, so a coastal point falling on a sea pixel would read as a
    full chain of zeros. A point whose FFMC was not sampled is dropped for
    the same reason -- nothing says it is on land.
    """
    by_point: dict[Point, dict[Component, float]] = {}
    for component, values in samples.items():
        if values is None:
            continue
        for point, value in values.items():
            by_point.setdefault(point, {})[component] = value
    return {point: chain for point, chain in by_point.items() if chain.get("ffmc", 0.0) > 0.0}


def check_tiff(content_type: str, body: bytes) -> bytes:
    """Return ``body`` if it is a GeoTIFF, else raise :class:`EffisError`."""
    if not content_type.startswith("image/tiff"):
        raise EffisError(f"EFFIS WMS did not return a GeoTIFF: {describe(body)}")
    return body


async def fetch_fwi(
    client: httpx.AsyncClient,
    day: date,
    points: list[Point],
    bbox: BoxLike,
    *,
    component: Component = "fwi",
    step: float = DEFAULT_STEP,
    url: str = WMS_URL,
    retry: RetryPolicy | None = None,
) -> dict[Point, float] | None:
    """One component of the EFFIS chain for ``day``, sampled at ``points``.

    ``None`` means EFFIS has no data for that day. ``retry`` applies a
    ``limen_common.http.RetryPolicy``; without it the request is sent once.
    Network and HTTP errors that remain propagate; an XML error disguised as
    a 200 raises :class:`EffisError`.
    """
    params = fwi_params(day, bbox, component=component, step=step)
    if retry is None:
        response = await client.get(url, params=params)
    else:
        from limen_common.http import send

        response = await send(client, "GET", url, policy=retry, params=params)
    response.raise_for_status()
    tiff = check_tiff(response.headers.get("content-type", ""), response.content)
    return sample_fwi(tiff, points)
