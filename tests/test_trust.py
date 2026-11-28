"""How far a list of perimeters reaches."""

from __future__ import annotations

import json
from datetime import date

from effis_client import Trust, trust
from effis_client.trust import percentile
from tests.conftest import FIXTURES, MODIS


def test_the_reach_of_the_richer_layer() -> None:
    """Six real perimeters: Miglionico 2017, Matera 2020 to 2026."""
    reach = trust(json.loads(MODIS)["features"])
    assert reach == Trust(
        perimeters=6,
        first_year=2017,
        newest_fire=date(2026, 9, 29),
        smallest_ha=16.0,
        median_ha=81.5,
        under_30_ha_share=0.167,
        revised=6,
        revision_median_days=12.0,
        revision_p90_days=1649,
    )
    assert reach.as_dict()["newest_fire"] == "2026-09-29"


def test_the_poorer_layer_cannot_say_how_settled_it_is() -> None:
    reach = trust(json.loads((FIXTURES / "perimeters.geojson").read_bytes())["features"])
    assert reach.perimeters == 3
    assert reach.first_year == 2012
    assert reach.revised == 0
    assert reach.revision_median_days is None
    assert reach.revision_p90_days is None


def test_nothing_to_read_is_none_not_zero() -> None:
    assert trust([]) == Trust(0, None, None, None, None, None, 0, None, None)
    assert trust([{"properties": {"AREA_HA": "0"}}]).smallest_ha is None


def test_a_revision_before_the_fire_is_not_a_delay() -> None:
    wrong = {"properties": {"FIREDATE": "2024-08-15", "LASTUPDATE": "2024-08-01"}}
    assert trust([wrong]).revised == 0


def test_the_percentile_is_the_nearest_rank() -> None:
    assert percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 90) == 9
    assert percentile([7], 90) == 7
    assert percentile([1, 2], 50) == 1
