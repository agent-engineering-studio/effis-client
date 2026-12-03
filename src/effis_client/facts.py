"""The numbers an assistant may quote, each with where and when it was read.

A language model asked "how much burnt in Matera?" answers with a number,
whether it has one or not. :class:`Facts` gives it the number: every answer
is a plain dictionary, ready for JSON, that names the layer it came from,
the moment it was read and how far it can be trusted. The model words the
answer; it does not compute it. This is what the ``effis-client`` command
serves, what an assistant or a tool server can call (with
:data:`ANSWER_RULES` for whoever words the answer), and it can be used as it
is from Python::

    async with httpx.AsyncClient(timeout=60) as client:
        facts = Facts(client)
        await facts.burnt_areas(municipality="Matera")

* :meth:`Facts.burnt_areas`: fires and hectares per year over a box or in a
  municipality, what burnt, and how far the list reaches.
* :meth:`Facts.danger`: the official fire danger at a point, today and the
  next two days.
* :meth:`Facts.fire_context` (:meth:`Facts.fire_context_of` by id): one fire
  and the official danger of the days that led to it.
* :func:`bbox_from`: a box from four separate edges, or none.
* :func:`effis_client.errors.explain_error`: what a refusal of the library
  means, in words a reader can act on.

The rules every answer follows:

* a day whose raster is not there is ``"available": false`` with a ``null``
  value: never a zero, never a guess;
* a point on the sea mask (an FFMC of zero) is ``"on_land": false``, not a
  calm day;
* the FWI is a model run on a weather forecast, revised over time: each
  value says the day it is for, when it was read, the day of the run it is
  taken to come from (``issued_at``) and its lead time (``lead_days``);
* the hectares are the ones EFFIS states, never recomputed;
* every answer says how many requests it made (``requests``).

Rasters and perimeters are kept in memory, so a conversation that asks
about one place downloads each raster once. The raster cache is keyed by the
issue day as well as by the day it is for, so a long-lived object reads a
day ahead again once a newer run has replaced it, and it holds at most
``max_rasters`` rasters (the least recently used go first).

Requests go through ``limen_common.http`` (``retry``): 429, 5xx and
transport errors are tried again with a doubling wait.
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Iterable
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING, Any, Final

from limen_common.danger import effis_class
from limen_common.geo import BBox
from limen_common.http import RetryPolicy, send

from effis_client.errors import EffisError
from effis_client.fwi import (
    COMPONENTS,
    FIRST_DAY,
    WMS_URL,
    Component,
    check_tiff,
    forecast_issue,
    fwi_params,
    outlook_days,
    sample_fwi,
)
from effis_client.perimeters import (
    DEFAULT_MAX_FEATURES,
    DEFAULT_MAX_PAGES,
    EFFIS_WFS_URL,
    MODIS_FIRST_YEAR,
    MODIS_LAYER,
    BoxLike,
    Perimeters,
    burnt_by_year,
    in_municipality,
    perimeter_attributes,
    perimeters_params,
    read_pages,
    where_params,
)
from effis_client.trust import PARTIAL_UNDER_HA, trust

if TYPE_CHECKING:
    import httpx

Point = tuple[float, float]

#: How many rasters a :class:`Facts` keeps: a week of fire context with the
#: whole chain is 48, so this is a few conversations' worth.
MAX_RASTERS: Final = 256

#: The days before the start of a fire that :meth:`Facts.fire_context` reads.
DAYS_BEFORE: Final = 7
#: The oldest fire the richer layer is asked for.
OLDEST_FIRE: Final = date(2000, 1, 1)

NOT_AVAILABLE: Final = (
    "EFFIS has no raster for this day: not available, which is not low danger "
    f"(its rasters start on {FIRST_DAY.isoformat()} and reach two days after today)"
)
NOT_ON_LAND: Final = "the point falls on the sea mask of the raster: no value, which is not zero"
NOT_A_RISK: Final = (
    "the official EFFIS danger class of the weather, the same thresholds over all of Europe: "
    "it says nothing of what can burn at the place, and it is not an alert"
)
REVISED: Final = (
    "the FWI is computed from a weather forecast and revised: the value of a day read today "
    "can differ from the one read on that day"
)
PARTIAL: Final = (
    f"EFFIS maps fires under about {PARTIAL_UNDER_HA:.0f} ha only in part: "
    "small fires are missing, and a year with none listed is not a year with no fire"
)
CENTRE: Final = "the centre of the box that holds the perimeter"

ANSWER_RULES: Final[str] = """\
Burnt areas and official fire danger in Europe, from the open services of the
European Forest Fire Information System (EFFIS).

Rules for whoever answers with these functions (Facts.burnt_areas,
Facts.danger, Facts.fire_context_of):

- Every number you give must come from a result of these functions. Do not
  estimate, add up, average or extrapolate numbers yourself.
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
- The danger class is the official EFFIS class of the weather (low,
  moderate, high, very high, extreme, very extreme), with the same thresholds
  over all of Europe. It says nothing of what can burn at a place. It is not
  an alert and not a risk for a place.
- The FWI of a day is a model run on a weather forecast and is revised: a
  value read today for a past day can differ from the one published then.
  "lead_days" says how far ahead of its run the value is (0 to 2) and
  "issued_at" the day of that run, as inferred from the reading: a value
  two days ahead is less sure than one for today.
- "rank" in Facts.fire_context_of compares a fire with the others of its
  municipality that are in the box that was read: say "among the fires EFFIS
  lists there".
- For danger to people, point to the regional civil protection and to 112.

Data: EFFIS, Copernicus Emergency Management Service, CC BY 4.0.
"""
"""The rules for wording an answer from :class:`Facts`.

Meant for whoever builds an assistant or a tool server on these functions:
give it to the model as its instructions, so that it quotes the numbers of
the facts and nothing else, and says what a missing value means.
"""


def stamp(time: datetime) -> str:
    """A time as the facts write it: UTC, to the minute."""
    return time.astimezone(UTC).strftime("%Y-%m-%dT%H:%MZ")


class Facts:
    """The facts about burnt areas and fire danger, as plain dictionaries.

    ``client`` is yours (timeouts, proxies). ``clock`` gives the time of a
    reading, and through it the day "today" is; the default is the system
    clock in UTC. ``retry`` is the ``limen_common.http`` policy around each
    request (``None``: one try each); ``sleep`` is how it waits, for tests.
    ``max_features`` is the page size of the perimeters, ``max_pages`` how
    many pages are read before the list is called cut, ``max_rasters`` how
    many rasters are kept.
    """

    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        max_features: int = DEFAULT_MAX_FEATURES,
        max_pages: int = DEFAULT_MAX_PAGES,
        max_rasters: int = MAX_RASTERS,
        retry: RetryPolicy | None = RetryPolicy(),  # noqa: B008 - frozen, shared safely
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if max_rasters < 1:
            raise ValueError("max_rasters is from 1 up")
        self._client = client
        self._clock = clock
        self._max_features = max_features
        self._max_pages = max_pages
        self._max_rasters = max_rasters
        self._retry = retry
        self._sleep = sleep
        self._perimeters: dict[str, Perimeters] = {}
        #: (issue day, day, component, box) -> GeoTIFF, least recently used first.
        self._rasters: OrderedDict[tuple[date, date, Component, BBox], bytes] = OrderedDict()
        #: Requests sent since the object was made.
        self.requests = 0

    # ------------------------------------------------------------------ burnt areas

    async def burnt_areas(
        self,
        *,
        municipality: str | None = None,
        province: str | None = None,
        bbox: BoxLike | None = None,
        since: int | None = None,
    ) -> dict[str, Any]:
        """Fires and hectares per year in a municipality, or over a box.

        Read from the richer layer (:data:`effis_client.MODIS_LAYER`), the
        one that names the municipality. With ``municipality`` alone the
        server filters by name, exactly as EFFIS writes it ("Matera");
        ``province`` tells two places of the same name apart. With ``bbox``
        every perimeter of the box is read, and ``municipality`` then picks
        among them. ``since`` keeps the fires from that year on.

        ``trust`` says how far the list that was read reaches. ``places``
        lists the municipalities found: more than one under one name is two
        different places.
        """
        before = self.requests
        if bbox is not None:
            result = await self._read_box(bbox)
            features = result.features
            if municipality is not None:
                features = in_municipality(features, municipality)
        elif municipality is not None:
            where = {"COMMUNE": municipality} | ({"PROVINCE": province} if province else {})
            result = await self._read_where(where)
            features = result.features
        else:
            raise ValueError("say where: a municipality, or a box")
        if since is not None:
            features = [f for f in features if (_year(f) or 0) >= since]
        fires = [perimeter_attributes(feature) for feature in features]
        totals = burnt_by_year(features)
        largest = max(fires, key=lambda a: a.area_ha or 0.0, default=None)
        notes = [PARTIAL]
        if result.truncated:
            notes.append(
                f"the list is cut: {result.pages} pages of {self._max_features} perimeters "
                "were read and the server still had more; ask for a smaller place"
            )
        if municipality is not None and not fires:
            notes.append(
                f"no perimeter is assigned to {municipality!r}: either EFFIS lists no fire "
                "there, or it writes the name differently (the match is exact, capitals included)"
            )
        return {
            "place": {
                "municipality": municipality,
                "province": province,
                "bbox": None if bbox is None else list(bbox),
                "since": since,
            },
            "places": sorted(
                {f"{a.municipality} ({a.province}, {a.country})" for a in fires if a.municipality}
            ),
            "source": self._source(MODIS_LAYER, EFFIS_WFS_URL)
            | {
                "perimeters_read": result.fetched,
                "pages": result.pages,
                "truncated": result.truncated,
                "layer_first_year": MODIS_FIRST_YEAR,
            },
            "fires": len(fires),
            "area_ha": round(sum(a.area_ha or 0.0 for a in fires), 1),
            "years": [
                {"year": year, "fires": total.fires, "area_ha": round(total.area_ha, 1)}
                for year, total in totals.items()
            ],
            "largest": None if largest is None else _fire(largest),
            "list": [_fire(a) for a in sorted(fires, key=lambda a: _iso(a.fire_date) or "")],
            "land_cover_pct": _land_cover(fires),
            "trust": trust(result.features).as_dict(),
            "notes": notes,
            "requests": self.requests - before,
        }

    # ------------------------------------------------------------------ danger

    async def danger(
        self, lon: float, lat: float, *, day: date | str | None = None
    ) -> dict[str, Any]:
        """The official fire danger at a point on ``day`` and the two days after.

        ``day`` is a date or its ISO text (``"2026-08-14"``), today (UTC)
        when left out; a text that is not a day raises ``ValueError``. Each
        day has the FWI, rounded to 0.1, and its official EFFIS class, or
        says why it has neither.
        """
        before = self.requests
        if isinstance(day, str):
            day = date.fromisoformat(day)
        first = day or self._clock().date()
        point = (lon, lat)
        days = [await self._day(point, when, ("fwi", "ffmc")) for when in outlook_days(first)]
        return {
            "place": {"lon": lon, "lat": lat},
            "source": self._source("mf010.fwi", WMS_URL),
            "days": days,
            "notes": [NOT_A_RISK, REVISED],
            "requests": self.requests - before,
        }

    # ------------------------------------------------------------------ fire context

    async def fire_context(
        self,
        feature: dict[str, Any],
        *,
        history: Iterable[dict[str, Any]] | None = None,
        days_before: int = DAYS_BEFORE,
        chain_every_day: bool = False,
    ) -> dict[str, Any]:
        """One fire, and the official danger of the days that led to it.

        For the start day and the ``days_before`` days before it: the FWI at
        the centre of the perimeter and its official class, so that the
        build-up shows. The whole chain (FFMC, DMC, DC, ISI, BUI) is read
        for the start day, or for every day with ``chain_every_day``.
        ``history`` is the set the fire is ranked in: the perimeters of its
        municipality when the layer names one, else all of them.

        Requests: two per day, plus four for the chain of the start day (20
        with the defaults); six per day with ``chain_every_day`` (48).
        """
        before = self.requests
        fire = perimeter_attributes(feature)
        if fire.fire_date is None:
            raise EffisError("the perimeter has no readable start day: no day to read the FWI of")
        point = centre(feature)
        days = []
        for offset in range(days_before, -1, -1):
            when = fire.fire_date - timedelta(days=offset)
            whole = chain_every_day or offset == 0
            days.append(await self._day(point, when, COMPONENTS if whole else ("fwi", "ffmc")))
        earlier = [d["fwi"] for d in days[:-1] if d["fwi"] is not None]
        return {
            "fire": _fire(fire)
            | {
                "final_day": _iso(fire.final_date),
                "last_update": _iso(fire.last_update),
                "natura2000_pct": _round(fire.natura2000_pct),
            },
            "point": {"lon": round(point[0], 4), "lat": round(point[1], 4), "method": CENTRE},
            "source": self._source("mf010.*", WMS_URL),
            "start_day": days[-1],
            "days": days,
            "days_available": sum(d["fwi"] is not None for d in days),
            "fwi_max_before": max(earlier, default=None),
            "rank": _rank(fire, feature, history),
            "notes": [NOT_A_RISK, REVISED, PARTIAL],
            "requests": self.requests - before,
        }

    async def fire(self, fire_id: str) -> dict[str, Any]:
        """The feature of the richer layer with this id."""
        result = await self._read_where({"id": str(fire_id)})
        if not result.features:
            raise EffisError(
                f"no fire {fire_id!r} in {MODIS_LAYER}: ids are the ones burnt_areas lists"
            )
        return result.features[0]

    async def fire_context_of(
        self, fire_id: str, *, chain_every_day: bool = False
    ) -> dict[str, Any]:
        """:meth:`fire_context` of the fire with this id, ranked in its municipality.

        Four requests more than :meth:`fire_context`: the fire, and the fires
        of its municipality, each a page and the empty page that ends it.
        """
        before = self.requests
        feature = await self.fire(fire_id)
        fire = perimeter_attributes(feature)
        history = None
        if fire.municipality:
            where = {"COMMUNE": fire.municipality} | (
                {"PROVINCE": fire.province} if fire.province else {}
            )
            history = (await self._read_where(where)).features
        sheet = await self.fire_context(feature, history=history, chain_every_day=chain_every_day)
        return sheet | {"requests": self.requests - before}

    async def perimeters(
        self, *, municipality: str | None = None, bbox: BoxLike | None = None
    ) -> list[dict[str, Any]]:
        """The perimeters of a municipality or of a box, as GeoJSON features."""
        if bbox is not None:
            features = (await self._read_box(bbox)).features
            return features if municipality is None else in_municipality(features, municipality)
        if municipality is None:
            raise ValueError("say where: a municipality, or a box")
        return (await self._read_where({"COMMUNE": municipality})).features

    # ------------------------------------------------------------------ reading

    def _source(self, layer: str, url: str) -> dict[str, Any]:
        return {
            "layer": layer,
            "url": url,
            "read_at": stamp(self._clock()),
            "licence": "CC BY 4.0, European Forest Fire Information System (EFFIS)",
        }

    async def _get(self, url: str, params: dict[str, str]) -> httpx.Response:
        """One request, counted, through the retry policy; HTTP errors raise."""
        self.requests += 1
        if self._retry is None:
            response = await self._client.get(url, params=params)
        else:
            response = await send(
                self._client, "GET", url, policy=self._retry, sleep=self._sleep, params=params
            )
        response.raise_for_status()
        return response

    async def _read_box(self, bbox: BoxLike) -> Perimeters:
        params = perimeters_params(bbox, layer=MODIS_LAYER, max_features=self._max_features)
        return await self._read(params)

    async def _read_where(self, equals: dict[str, str]) -> Perimeters:
        params = where_params(equals, layer=MODIS_LAYER, max_features=self._max_features)
        return await self._read(params)

    async def _read(self, params: dict[str, str]) -> Perimeters:
        key = params.get("bbox") or params["filter"]
        if key not in self._perimeters:

            async def page(params: dict[str, str]) -> bytes:
                response = await self._get(EFFIS_WFS_URL, params)
                return b"" if response.status_code == 204 else response.content

            self._perimeters[key] = await read_pages(
                page,
                params,
                start=OLDEST_FIRE,
                end=self._clock().date(),
                max_features=self._max_features,
                max_pages=self._max_pages,
            )
        return self._perimeters[key]

    async def _sample(self, point: Point, day: date, component: Component) -> float | None:
        """The value under the point, ``None`` when the day has no raster."""
        bbox = box_around(point)
        issued = forecast_issue(day, self._clock().date()).issued_on
        key = (issued, day, component, bbox)
        if key in self._rasters:
            self._rasters.move_to_end(key)
        else:
            response = await self._get(WMS_URL, fwi_params(day, bbox, component=component))
            self._rasters[key] = check_tiff(
                response.headers.get("content-type", ""), response.content
            )
            while len(self._rasters) > self._max_rasters:
                self._rasters.popitem(last=False)
        values = sample_fwi(self._rasters[key], [point])
        return None if values is None else values.get(point)

    async def _day(
        self, point: Point, day: date, components: tuple[Component, ...]
    ) -> dict[str, Any]:
        """One day at a point: the FWI and its class, or why there is none."""
        read = {c: await self._sample(point, day, c) for c in components}
        now = self._clock()
        issue = forecast_issue(day, now.date())
        out: dict[str, Any] = {
            "day": day.isoformat(),
            "read_at": stamp(now),
            "issued_at": issue.issued_on.isoformat(),
            "lead_days": issue.lead_days,
        }
        if read["fwi"] is None:
            return out | {"available": False, "fwi": None, "class": None, "why": NOT_AVAILABLE}
        if not (read.get("ffmc") or 0.0) > 0.0:
            return out | {
                "available": True,
                "on_land": False,
                "fwi": None,
                "class": None,
                "why": NOT_ON_LAND,
            }
        fwi = round(read["fwi"], 1)
        out |= {"available": True, "on_land": True, "fwi": fwi, "class": effis_class(fwi)}
        if len(components) > 2:
            out["chain"] = {c: _round(v) for c, v in read.items() if c != "fwi"}
        return out


def bbox_from(
    west: float | None = None,
    south: float | None = None,
    east: float | None = None,
    north: float | None = None,
) -> BBox | None:
    """A box (west, south, east, north) in degrees from four separate edges.

    For callers that take the edges one by one, as a tool with flat
    arguments does: ``None`` when no edge is given, the box when all four
    are, ``ValueError`` when only some are, or when west is not less than
    east or south not less than north. The result goes to
    :meth:`Facts.burnt_areas` as ``bbox``.
    """
    edges = (west, south, east, north)
    if all(edge is None for edge in edges):
        return None
    if west is None or south is None or east is None or north is None:
        raise ValueError("a box needs all four edges: west, south, east, north")
    if not (west < east and south < north):
        raise ValueError(f"a box is west < east and south < north: {list(edges)}")
    return BBox.of(west, south, east, north)


def centre(feature: dict[str, Any]) -> Point:
    """The centre of the box that holds a perimeter: (lon, lat).

    Not the centroid: no geometry library is needed, and for the pixel of a
    10 km raster the two are the same place.
    """
    lons: list[float] = []
    lats: list[float] = []
    _walk((feature.get("geometry") or {}).get("coordinates"), lons, lats)
    if not lons:
        raise EffisError("the perimeter has no geometry: no place to read the FWI at")
    return ((min(lons) + max(lons)) / 2, (min(lats) + max(lats)) / 2)


def box_around(point: Point, half: float = 0.5) -> BBox:
    """A one-degree box on a 0.1-degree lattice that holds the point.

    Points close to each other get the same box, hence the same raster.
    """
    lon, lat = round(point[0], 1), round(point[1], 1)
    return BBox(
        round(lon - half, 1),
        round(lat - half, 1),
        round(lon + half, 1),
        round(lat + half, 1),
    )


def _walk(coordinates: Any, lons: list[float], lats: list[float]) -> None:
    if not isinstance(coordinates, list | tuple) or not coordinates:
        return
    if isinstance(coordinates[0], int | float):
        lons.append(float(coordinates[0]))
        lats.append(float(coordinates[1]))
        return
    for part in coordinates:
        _walk(part, lons, lats)


def _year(feature: dict[str, Any]) -> int | None:
    day = perimeter_attributes(feature).fire_date
    return None if day is None else day.year


def _iso(day: date | None) -> str | None:
    return None if day is None else day.isoformat()


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 1)


def _fire(fire: Any) -> dict[str, Any]:
    return {
        "id": fire.id,
        "day": _iso(fire.fire_date),
        "area_ha": fire.area_ha,
        "municipality": fire.municipality,
        "province": fire.province,
        "land_cover_pct": {k: round(v, 1) for k, v in fire.land_cover.items() if round(v, 1) > 0},
    }


def _land_cover(fires: list[Any]) -> dict[str, float]:
    """Percent of all the burnt hectares per land cover, weighted by area."""
    total = sum(f.area_ha or 0.0 for f in fires if f.land_cover)
    if total <= 0:
        return {}
    shares: dict[str, float] = {}
    for fire in fires:
        for name, pct in fire.land_cover.items():
            shares[name] = shares.get(name, 0.0) + pct * (fire.area_ha or 0.0)
    return {name: round(v / total, 1) for name, v in shares.items() if round(v / total, 1) > 0}


def _rank(
    fire: Any, feature: dict[str, Any], history: Iterable[dict[str, Any]] | None
) -> dict[str, Any] | None:
    """Where the fire stands by area among the others: 1 is the largest."""
    if history is None or fire.area_ha is None:
        return None
    others = [perimeter_attributes(f) for f in history if f is not feature]
    others = [o for o in others if o.id is None or o.id != fire.id]
    among = "all the perimeters given"
    if fire.municipality:
        others = [o for o in others if o.municipality == fire.municipality]
        among = f"the perimeters EFFIS assigns to {fire.municipality}"
    areas = [o.area_ha for o in others if o.area_ha is not None]
    years = [o.fire_date.year for o in others if o.fire_date is not None]
    if fire.fire_date is not None:
        years.append(fire.fire_date.year)
    return {
        "by_area": 1 + sum(a > fire.area_ha for a in areas),
        "of": len(areas) + 1,
        "among": among,
        "from_year": min(years) if years else None,
    }


__all__ = [
    "ANSWER_RULES",
    "DAYS_BEFORE",
    "MAX_RASTERS",
    "BBox",
    "Facts",
    "bbox_from",
    "box_around",
    "centre",
    "stamp",
]
