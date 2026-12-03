"""How much to trust the burnt areas of a place: what the layer can and cannot show.

A list of perimeters says nothing about the fires that are not in it. These
figures, computed from the features themselves, say what the list reaches:
since when, down to which size, and how settled its rows are.

They are meant for the richer layer (:data:`effis_client.MODIS_LAYER`),
which carries the day of the last revision. On ``nrt.ba.poly`` the revision
figures are ``None``.

Read on the box of Basilicata and its surroundings (2026-11-28, 843
perimeters): first year 2016, smallest mapped fire under 1 ha, median 22 ha,
59 % under 30 ha; the last revision follows the fire by a median of 5 days
and by 534 days at the 90th percentile.

What the figures do not say: how many fires EFFIS missed. The mapping works
on satellite images of 10 to 20 m (Sentinel-2) and 250 m (MODIS) pixels:
EFFIS states that fires under about 30 ha are mapped only in part. For the
small fires of Italy the regional registers are the reference, not this.
"""

from __future__ import annotations

import statistics
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import date
from typing import Any

from limen_common.stats import quantile

from effis_client.perimeters import perimeter_attributes

#: Under this size EFFIS says its mapping is partial.
PARTIAL_UNDER_HA = 30.0


@dataclass(frozen=True, slots=True)
class Trust:
    """What a set of perimeters reaches. ``None``: the set cannot say."""

    perimeters: int
    #: The year of the oldest fire: before it, no fire means no data.
    first_year: int | None
    newest_fire: date | None
    #: The smallest area above zero, in hectares: how small a fire is mapped.
    smallest_ha: float | None
    median_ha: float | None
    #: Share of the perimeters under :data:`PARTIAL_UNDER_HA`, 0 to 1.
    under_30_ha_share: float | None
    #: Perimeters that state the day of their last revision.
    revised: int
    #: Days from the start of the fire to the last revision of its row:
    #: median and 90th percentile. A high 90th percentile is reprocessing of
    #: past seasons, not a late first mapping.
    revision_median_days: float | None
    revision_p90_days: int | None

    def as_dict(self) -> dict[str, Any]:
        """Plain types, ready for JSON."""
        out = asdict(self)
        out["newest_fire"] = None if self.newest_fire is None else self.newest_fire.isoformat()
        return out


def trust(features: Iterable[dict[str, Any]]) -> Trust:
    """The reach of a set of perimeters: years, sizes, revisions."""
    attributes = [perimeter_attributes(feature) for feature in features]
    days = [a.fire_date for a in attributes if a.fire_date is not None]
    areas = sorted(a.area_ha for a in attributes if a.area_ha is not None and a.area_ha > 0)
    lags = sorted(
        (a.last_update - a.fire_date).days
        for a in attributes
        if a.last_update is not None and a.fire_date is not None and a.last_update >= a.fire_date
    )
    return Trust(
        perimeters=len(attributes),
        first_year=min(days).year if days else None,
        newest_fire=max(days) if days else None,
        smallest_ha=areas[0] if areas else None,
        median_ha=statistics.median(areas) if areas else None,
        under_30_ha_share=(
            round(sum(a < PARTIAL_UNDER_HA for a in areas) / len(areas), 3) if areas else None
        ),
        revised=len(lags),
        revision_median_days=statistics.median(lags) if lags else None,
        revision_p90_days=_nearest(lags, 0.9),
    )


def percentile(ordered: list[int], share: int) -> int:
    """The nearest-rank percentile of a non-empty list.

    A thin alias of ``limen_common.stats.quantile(..., method="nearest")``,
    kept for one minor release: the method is still nearest rank, so the
    90th percentile of the revision lags is one of the lags, never an
    interpolated day.
    """
    value = quantile(ordered, share / 100, method="nearest")
    if value is None:
        raise ValueError("a percentile needs at least one value")
    return int(value)


def _nearest(values: list[int], q: float) -> int | None:
    value = quantile(values, q, method="nearest")
    return None if value is None else int(value)
