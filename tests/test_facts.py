"""The facts: every number with its source, and nothing invented where data are missing."""

from __future__ import annotations

import asyncio
import json
import re
from datetime import date, timedelta
from typing import Any

import httpx
import pytest

import effis_client
from effis_client import ANSWER_RULES, EffisError, Facts, bbox_from, check_text, explain_error
from effis_client.facts import box_around, centre, stamp
from tests.conftest import BOX, MATERA, MODIS, NOW, SEA, Effis


def facts(effis: Effis) -> Facts:
    return Facts(effis.client(), clock=lambda: NOW)


def run[T](coroutine: Any) -> Any:
    return asyncio.run(coroutine)


def feature(fire_id: str) -> dict[str, Any]:
    found: dict[str, Any] = next(
        f for f in json.loads(MODIS)["features"] if f["properties"]["id"] == fire_id
    )
    return found


def test_the_burnt_areas_of_a_municipality(effis: Effis) -> None:
    answer = run(facts(effis).burnt_areas(bbox=BOX, municipality="Matera"))
    assert answer["fires"] == 5
    assert answer["area_ha"] == 421.0
    assert answer["years"] == [
        {"year": 2020, "fires": 1, "area_ha": 129.0},
        {"year": 2023, "fires": 1, "area_ha": 160.0},
        {"year": 2024, "fires": 1, "area_ha": 16.0},
        {"year": 2026, "fires": 2, "area_ha": 116.0},
    ]
    assert answer["largest"] == {
        "id": "219227",
        "day": "2023-08-25",
        "area_ha": 160.0,
        "municipality": "Matera",
        "province": "Matera",
        "land_cover_pct": answer["largest"]["land_cover_pct"],
    }
    assert sum(answer["largest"]["land_cover_pct"].values()) == pytest.approx(100.0, abs=0.3)
    assert answer["requests"] == 2  # one page, and the empty page that ends it


def test_an_answer_says_where_and_when_it_was_read(effis: Effis) -> None:
    source = run(facts(effis).burnt_areas(bbox=BOX))["source"]
    assert source["layer"] == "ms:modis.ba.poly"
    assert source["url"].endswith("/effis")
    assert source["read_at"] == "2026-11-01T09:30Z"
    assert source["perimeters_read"] == 6
    assert source["truncated"] is False
    assert source["pages"] == 2
    assert source["layer_first_year"] == 2016
    assert effis.asked[0]["typename"] == "ms:modis.ba.poly"


def test_the_land_cover_is_weighted_by_the_hectares(effis: Effis) -> None:
    cover = run(facts(effis).burnt_areas(bbox=BOX, municipality="Matera"))["land_cover_pct"]
    assert sum(cover.values()) == pytest.approx(100.0, abs=0.3)
    assert max(cover, key=lambda name: cover[name]) == "agriculture"


def test_the_trust_rests_on_the_whole_box_not_on_one_municipality(effis: Effis) -> None:
    answer = run(facts(effis).burnt_areas(bbox=BOX, municipality="Matera", since=2026))
    assert answer["fires"] == 2
    assert answer["trust"]["perimeters"] == 6
    assert answer["trust"]["first_year"] == 2017
    assert "only in part" in answer["notes"][0]


def test_a_municipality_with_no_fire_listed_is_empty_not_an_error(effis: Effis) -> None:
    answer = run(facts(effis).burnt_areas(bbox=BOX, municipality="Altamura"))
    assert (answer["fires"], answer["area_ha"], answer["years"]) == (0, 0.0, [])
    assert answer["largest"] is None
    assert answer["land_cover_pct"] == {}


def test_a_cut_answer_says_it_is_cut(effis: Effis) -> None:
    capped = Facts(effis.client(), clock=lambda: NOW, max_features=2, max_pages=2)
    answer = run(capped.burnt_areas(bbox=BOX))
    assert answer["source"]["truncated"] is True
    assert answer["source"]["perimeters_read"] == 4
    assert "cut" in answer["notes"][-1]


def test_every_page_is_read_until_an_empty_one(effis: Effis) -> None:
    """Six perimeters in pages of four: nothing is lost at the cap (issue #13)."""
    paged = Facts(effis.client(), clock=lambda: NOW, max_features=4)
    answer = run(paged.burnt_areas(bbox=BOX))
    assert answer["source"]["perimeters_read"] == 6
    assert answer["source"]["truncated"] is False
    assert [a["startindex"] for a in effis.asked] == ["0", "4", "8"]
    assert answer["requests"] == 3


def test_the_perimeters_are_asked_for_once(effis: Effis) -> None:
    one = facts(effis)

    async def twice() -> int:
        await one.burnt_areas(bbox=BOX)
        return int((await one.burnt_areas(bbox=BOX, municipality="Matera"))["requests"])

    assert run(twice()) == 0
    assert one.requests == 2


def test_the_danger_of_today_and_the_next_two_days(effis: Effis) -> None:
    answer = run(facts(effis).danger(*MATERA))
    assert [d["day"] for d in answer["days"]] == ["2026-11-01", "2026-11-02", "2026-11-03"]
    assert all(d["available"] and d["on_land"] for d in answer["days"])
    assert answer["days"][0]["fwi"] == 10.3
    assert answer["days"][0]["class"] == "low"
    assert answer["days"][0]["read_at"] == "2026-11-01T09:30Z"
    assert [d["issued_at"] for d in answer["days"]] == ["2026-11-01"] * 3
    assert [d["lead_days"] for d in answer["days"]] == [0, 1, 2]
    assert answer["source"]["layer"] == "mf010.fwi"
    assert answer["requests"] == 6  # the FWI and the FFMC of three days


def test_a_day_without_a_raster_is_not_available_never_a_zero(effis: Effis) -> None:
    days = run(facts(effis).danger(*MATERA, day=date(2026, 11, 3)))["days"]
    assert days[0]["available"] is True
    for day in days[1:]:
        assert day["available"] is False
        assert day["fwi"] is None and day["class"] is None
        assert "not available" in day["why"]


def test_a_point_on_the_sea_mask_has_no_value(effis: Effis) -> None:
    day = run(facts(effis).danger(*SEA))["days"][0]
    assert day["available"] is True and day["on_land"] is False
    assert day["fwi"] is None and day["class"] is None
    assert "sea mask" in day["why"]


def test_the_context_of_a_fire(effis: Effis) -> None:
    one = facts(effis)
    sheet = run(one.fire_context(feature("740998"), history=json.loads(MODIS)["features"]))
    assert sheet["fire"]["id"] == "740998"
    assert sheet["fire"]["day"] == "2026-09-13"
    assert sheet["fire"]["area_ha"] == 67.0
    assert sheet["fire"]["last_update"] == "2026-09-18"
    assert sheet["point"]["method"].startswith("the centre of the box")
    assert [d["day"] for d in sheet["days"]] == [f"2026-09-{n:02d}" for n in range(6, 14)]
    assert sheet["start_day"] == sheet["days"][-1]
    assert set(sheet["start_day"]["chain"]) == {"ffmc", "dmc", "dc", "isi", "bui"}
    assert "chain" not in sheet["days"][0]
    assert sheet["rank"] == {
        "by_area": 3,
        "of": 5,
        "among": "the perimeters EFFIS assigns to Matera",
        "from_year": 2020,
    }


def test_the_context_says_how_many_requests_it_made(effis: Effis) -> None:
    one = facts(effis)
    assert run(one.fire_context(feature("740998")))["requests"] == 20
    assert run(one.fire_context(feature("740998")))["requests"] == 0  # all in memory
    other = facts(Effis())
    assert run(other.fire_context(feature("740998"), chain_every_day=True))["requests"] == 48
    assert run(other.fire_context(feature("740998"), days_before=0))["requests"] == 0


def test_a_missing_day_in_the_context_is_a_gap_not_a_zero(effis: Effis) -> None:
    sheet = run(facts(effis).fire_context(feature("740998")))
    gap = sheet["days"][-2]
    assert gap["day"] == "2026-09-12"
    assert gap["available"] is False and gap["fwi"] is None
    assert sheet["days_available"] == 7
    assert sheet["fwi_max_before"] == 10.3


def test_a_fire_before_the_rasters_has_a_context_with_no_danger(effis: Effis) -> None:
    effis.missing |= {date(2020, 8, day) for day in range(16, 24)}
    sheet = run(facts(effis).fire_context(feature("42420")))
    assert sheet["days_available"] == 0
    assert sheet["fwi_max_before"] is None
    assert sheet["start_day"]["available"] is False
    assert sheet["rank"] is None  # no history given


def test_without_a_municipality_the_rank_is_among_all(effis: Effis) -> None:
    fires = [
        {"properties": {"id": str(n), "initialdate": f"202{n}-08-01", "area": str(n * 100)}}
        | {"geometry": {"type": "Point", "coordinates": [16.6, 40.6]}}
        for n in (1, 2, 3)
    ]
    rank = run(facts(effis).fire_context(fires[1], history=fires, days_before=0))["rank"]
    assert rank == {
        "by_area": 2,
        "of": 3,
        "among": "all the perimeters given",
        "from_year": 2021,
    }


def test_a_fire_with_no_day_or_no_place_cannot_have_a_context(effis: Effis) -> None:
    with pytest.raises(EffisError, match="no readable start day"):
        run(facts(effis).fire_context({"properties": {"id": "1"}}))
    with pytest.raises(EffisError, match="no geometry"):
        run(facts(effis).fire_context({"properties": {"FIREDATE": "2026-09-13"}}))


def test_a_municipality_is_asked_for_by_name(effis: Effis) -> None:
    answer = run(facts(effis).burnt_areas(municipality="Matera"))
    assert answer["fires"] == 5
    assert answer["places"] == ["Matera (Matera, IT)"]
    assert [f["id"] for f in answer["list"]] == ["42420", "219227", "232097", "740998", "797649"]
    assert answer["trust"]["perimeters"] == 5  # of what was read: the municipality alone
    assert "bbox" not in effis.asked[0]
    assert effis.asked[0]["filter"] == (
        "<Filter><PropertyIsEqualTo><PropertyName>COMMUNE</PropertyName>"
        "<Literal>Matera</Literal></PropertyIsEqualTo></Filter>"
    )


def test_a_province_tells_two_places_of_one_name_apart(effis: Effis) -> None:
    assert run(facts(effis).burnt_areas(municipality="Matera", province="Matera"))["fires"] == 5
    assert "<And>" in effis.asked[0]["filter"]
    assert run(facts(effis).burnt_areas(municipality="Matera", province="Bari"))["fires"] == 0


def test_no_fire_listed_is_not_proof_of_no_fire(effis: Effis) -> None:
    answer = run(facts(effis).burnt_areas(municipality="matera"))
    assert answer["fires"] == 0 and answer["places"] == []
    assert "writes the name differently" in answer["notes"][-1]


def test_a_place_must_be_said(effis: Effis) -> None:
    with pytest.raises(ValueError, match="say where"):
        run(facts(effis).burnt_areas())
    with pytest.raises(ValueError, match="say where"):
        run(facts(effis).perimeters())


def test_a_fire_is_found_by_its_id(effis: Effis) -> None:
    one = facts(effis)
    assert run(one.fire("42420"))["properties"]["COMMUNE"] == "Matera"
    assert len(run(one.perimeters(bbox=BOX))) == 6
    assert len(run(one.perimeters(bbox=BOX, municipality="Matera"))) == 5
    assert len(run(one.perimeters(municipality="Miglionico"))) == 1
    with pytest.raises(EffisError, match="no fire '999'"):
        run(one.fire("999"))


def test_the_context_by_id_is_ranked_in_the_municipality(effis: Effis) -> None:
    sheet = run(facts(effis).fire_context_of("740998"))
    assert sheet["rank"]["by_area"] == 3 and sheet["rank"]["of"] == 5
    # the fire and its municipality, two pages each, and 20 rasters
    assert sheet["requests"] == 24
    assert run(facts(Effis()).fire_context_of("740998", chain_every_day=True))["requests"] == 52


def test_a_text_written_from_a_sheet_is_checked_against_it(effis: Effis) -> None:
    sheet = run(facts(effis).fire_context(feature("740998")))
    faithful = "The fire of 13 September 2026 burnt 67 ha; the FWI of the day was 10.3 (low)."
    assert check_text(faithful, sheet) == []
    assert check_text("It burnt 670 ha with an FWI of 55.", sheet) == ["670", "55"]


def test_the_centre_is_of_the_box_that_holds_the_perimeter() -> None:
    polygon = {"type": "Polygon", "coordinates": [[[16.0, 40.0], [17.0, 40.0], [16.2, 41.0]]]}
    assert centre({"geometry": polygon}) == (16.5, 40.5)
    multi = {"type": "MultiPolygon", "coordinates": [polygon["coordinates"], [[[18.0, 42.0]]]]}
    assert centre({"geometry": multi}) == (17.0, 41.0)


def test_close_points_share_a_raster() -> None:
    assert box_around((16.6044, 40.6122)) == (16.1, 40.1, 17.1, 41.1)
    assert box_around((16.62, 40.58)) == (16.1, 40.1, 17.1, 41.1)


def test_times_are_written_in_utc_to_the_minute() -> None:
    assert stamp(NOW) == "2026-11-01T09:30Z"


def test_a_day_can_be_given_as_iso_text(effis: Effis) -> None:
    answer = run(facts(effis).danger(*MATERA, day="2026-11-01"))
    assert answer["days"][0]["day"] == "2026-11-01"
    assert answer["days"][0]["class"] == "low"
    assert answer["requests"] == 6
    with pytest.raises(ValueError, match="Invalid isoformat"):
        run(facts(effis).danger(*MATERA, day="tomorrow"))


def test_a_box_from_four_edges(effis: Effis) -> None:
    assert bbox_from() is None
    box = bbox_from(west=16.4, south=40.5, east=16.8, north=40.8)
    assert box == (16.4, 40.5, 16.8, 40.8)
    assert run(facts(effis).burnt_areas(bbox=box))["fires"] == 6
    with pytest.raises(ValueError, match="all four edges"):
        bbox_from(west=16.4, south=40.5)
    with pytest.raises(ValueError, match="west < east"):
        bbox_from(16.8, 40.5, 16.4, 40.8)


def test_what_the_library_refuses_is_explained_in_words(effis: Effis) -> None:
    with pytest.raises(EffisError) as unknown:
        run(facts(effis).fire_context_of("999"))
    assert "no fire '999'" in (explain_error(unknown.value) or "")
    for exc, said in [
        (EffisError("LayerNotDefined"), "LayerNotDefined"),
        (ValueError("not a day"), "not a day"),
        (httpx.ConnectError("no route"), r"did not answer .*try again in a minute"),
        (ImportError("No module named 'rasterio'"), r"pip install 'effis-client\[raster\]'"),
    ]:
        assert re.search(said, explain_error(exc) or "")
    assert explain_error(KeyError("bug")) is None


def test_the_answer_rules_forbid_inventing_numbers() -> None:
    rules = " ".join(ANSWER_RULES.split())
    assert "must come from a result of these functions" in rules
    assert "not zero" in rules
    assert "not an alert" in rules
    assert "Facts.fire_context_of" in rules
    assert effis_client.ANSWER_RULES is ANSWER_RULES


# ---------------------------------------------------------------- the raster cache (issue #14)


def test_a_day_ahead_is_read_again_once_a_new_run_replaces_it(effis: Effis) -> None:
    """The cache is keyed by the issue day: yesterday's forecast is not served."""
    now = [NOW]
    one = Facts(effis.client(), clock=lambda: now[0])
    first = run(one.danger(*MATERA))
    assert first["requests"] == 6
    now[0] = NOW + timedelta(days=1)
    again = run(one.danger(*MATERA, day=date(2026, 11, 1)))
    # 1 Nov is past now, a new run for 2 Nov (lead 1 -> 0) and 3 Nov (2 -> 1)
    assert again["requests"] == 4
    assert [d["lead_days"] for d in again["days"]] == [0, 0, 1]


def test_the_raster_cache_is_bounded(effis: Effis) -> None:
    small = Facts(effis.client(), clock=lambda: NOW, max_rasters=2)
    run(small.danger(*MATERA))
    assert len(small._rasters) == 2
    with pytest.raises(ValueError, match="max_rasters"):
        Facts(effis.client(), max_rasters=0)


def test_a_503_is_tried_again(effis: Effis) -> None:
    from limen_common.http import RetryPolicy

    failures = [httpx.Response(503)]

    def flaky(request: httpx.Request) -> httpx.Response:
        return failures.pop() if failures else effis(request)

    waits: list[float] = []

    async def sleep(seconds: float) -> None:
        waits.append(seconds)

    one = Facts(
        httpx.AsyncClient(transport=httpx.MockTransport(flaky)),
        clock=lambda: NOW,
        retry=RetryPolicy(backoff_s=0.5),
        sleep=sleep,
    )
    assert run(one.burnt_areas(bbox=BOX))["fires"] == 6
    assert waits == [0.5]


def test_without_a_policy_a_503_raises(effis: Effis) -> None:
    one = Facts(
        httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(503))),
        clock=lambda: NOW,
        retry=None,
    )
    with pytest.raises(httpx.HTTPStatusError):
        run(one.burnt_areas(bbox=BOX))
