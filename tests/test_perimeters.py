"""Perimeters: the request MapServer accepts, and the local date window.

The fixture is a real response of the EFFIS WFS (2026-11-02, a small bbox
around Matera), trimmed to three perimeters: 2012, 2021 and 2026.
"""

from __future__ import annotations

import asyncio
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest

from effis_client import (
    DEFAULT_MAX_FEATURES,
    EFFIS_WFS_URL,
    LAND_COVER_FIELDS,
    LAYER,
    MODIS_LAYER,
    WFS_URL,
    EffisError,
    PerimeterAttributes,
    Perimeters,
    YearTotal,
    burnt_by_year,
    feature_date,
    fetch_perimeters,
    fetch_where,
    in_municipality,
    parse_perimeters,
    perimeter_attributes,
    perimeters_params,
    where_params,
)

FIXTURES = Path(__file__).parent / "fixtures"
BODY = (FIXTURES / "perimeters.geojson").read_bytes()
BBOX = (16.5, 40.3, 16.8, 40.6)


def test_the_service_is_mapserver_at_gwis() -> None:
    """`/gwis/ows` hangs, and `effis:ba.fires` does not exist."""
    assert WFS_URL.endswith("/gwis")
    assert LAYER == "nrt.ba.poly"


def test_params_are_lowercase_with_bbox_and_no_filter() -> None:
    """MapServer's WFS 1.1.0 refuses camelCase, ignores CQL_FILTER, and
    drops the connection when bbox and filter are combined."""
    params = perimeters_params(BBOX)
    assert params["typename"] == "nrt.ba.poly"
    assert params["outputformat"] == "geojson"
    assert params["bbox"] == "16.5,40.3,16.8,40.6"
    assert params["maxfeatures"] == str(DEFAULT_MAX_FEATURES)
    assert all(k == k.lower() for k in params)
    assert "filter" not in params
    assert "CQL_FILTER" not in params


def test_the_date_window_is_applied_locally_and_inclusive() -> None:
    out = parse_perimeters(BODY, start=date(2021, 8, 13), end=date(2026, 12, 31))
    assert out.fetched == 3
    assert [feature_date(f) for f in out.features] == [date(2021, 8, 13), date(2026, 10, 3)]
    assert not out.truncated


def test_a_feature_without_a_date_is_kept() -> None:
    """Dropping it would lose a perimeter that is still real."""
    body = b'{"features": [{"properties": {"id": "1"}, "geometry": null}]}'
    out = parse_perimeters(body, start=date(2024, 1, 1), end=date(2024, 12, 31))
    assert len(out.features) == 1


@pytest.mark.parametrize(
    ("props", "expected"),
    [
        ({"initialdate": "2022-08-03 12:29:00"}, date(2022, 8, 3)),
        ({"firedate": "2019-07-01"}, date(2019, 7, 1)),
        ({"FIREDATE": "2018-06-30T00:00:00"}, date(2018, 6, 30)),
        ({"initialdate": "not a date"}, None),
        ({}, None),
    ],
)
def test_feature_date_reads_every_known_field(props: dict[str, str], expected: date | None) -> None:
    assert feature_date({"properties": props}) == expected


def test_a_response_at_the_cap_is_flagged_truncated() -> None:
    """At the cap the date filter saw a partial set: a gap would read as a
    quiet season."""
    out = parse_perimeters(BODY, start=date(2000, 1, 1), end=date(2030, 1, 1), max_features=3)
    assert out.truncated


def test_an_empty_body_is_an_empty_result() -> None:
    out = parse_perimeters(b"", start=date(2024, 1, 1), end=date(2024, 12, 31))
    assert out.features == [] and out.fetched == 0


def test_an_xml_error_disguised_as_200_raises() -> None:
    xml = (FIXTURES / "layer_not_defined.xml").read_bytes()
    with pytest.raises(EffisError, match="did not return GeoJSON: LayerNotDefined"):
        parse_perimeters(xml, start=date(2024, 1, 1), end=date(2024, 12, 31))


@pytest.mark.parametrize(
    "body",
    [
        b"[]",
        b"null",
        b'"text"',
        b'{"features": [1, 2]}',
        b'{"features": [{"properties": "text"}]}',
        b'{"features": [{"properties": [1]}]}',
    ],
)
def test_json_that_is_not_a_feature_collection_raises(body: bytes) -> None:
    with pytest.raises(EffisError, match="did not return a FeatureCollection"):
        parse_perimeters(body, start=date(2024, 1, 1), end=date(2024, 12, 31))


def test_feature_date_of_non_object_properties_is_none() -> None:
    assert feature_date({"properties": "text"}) is None


def test_a_collection_without_features_is_empty() -> None:
    out = parse_perimeters(
        b'{"type": "FeatureCollection", "features": null}',
        start=date(2024, 1, 1),
        end=date(2024, 12, 31),
    )
    assert out.features == [] and out.fetched == 0


def _client(handler: httpx.MockTransport) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=handler)


def test_fetch_sends_the_params_and_filters() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=BODY)

    async def run() -> int:
        async with _client(httpx.MockTransport(handler)) as client:
            out = await fetch_perimeters(
                client, BBOX, start=date(2026, 1, 1), end=date(2026, 12, 31)
            )
        return len(out.features)

    assert asyncio.run(run()) == 1
    assert seen[0].url.path == "/gwis"
    assert seen[0].url.params["typename"] == "nrt.ba.poly"


def test_fetch_treats_204_as_empty() -> None:
    async def run() -> int:
        transport = httpx.MockTransport(lambda _: httpx.Response(204))
        async with _client(transport) as client:
            out = await fetch_perimeters(
                client, BBOX, start=date(2026, 1, 1), end=date(2026, 12, 31)
            )
        return out.fetched

    assert asyncio.run(run()) == 0


def test_fetch_lets_http_errors_propagate() -> None:
    """Retry and degradation policy belong to the caller."""

    async def run() -> None:
        transport = httpx.MockTransport(lambda _: httpx.Response(503))
        async with _client(transport) as client:
            await fetch_perimeters(client, BBOX, start=date(2026, 1, 1), end=date(2026, 12, 31))

    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(run())


def test_a_non_xml_body_is_quoted() -> None:
    with pytest.raises(EffisError, match="'<html>"):
        parse_perimeters(b"<html>busy</html>", start=date(2024, 1, 1), end=date(2024, 12, 31))


def test_attributes_of_a_wfs_feature() -> None:
    """On the WFS the id is a property and the area a string of hectares."""
    first = parse_perimeters(BODY, start=date(2012, 1, 1), end=date(2012, 12, 31)).features[0]
    assert perimeter_attributes(first) == PerimeterAttributes(
        id="384188",
        fire_date=date(2012, 6, 18),
        area_ha=160.0,
        country=None,
        province=None,
        final_date=date(2012, 6, 18),
    )


def test_attributes_of_a_bulk_feature() -> None:
    """The bulk files spell the same things in capitals."""
    feature = {
        "id": 7,
        "properties": {
            "OBJECTID": 99,
            "FIREDATE": "2024-08-15",
            "AREA_HA": 12.5,
            "COUNTRY": "IT",
            "PROVINCE": "Matera",
        },
    }
    assert perimeter_attributes(feature) == PerimeterAttributes(
        id="7", fire_date=date(2024, 8, 15), area_ha=12.5, country="IT", province="Matera"
    )


@pytest.mark.parametrize(
    ("feature", "expected"),
    [
        ({"properties": {"id": "a"}}, "a"),
        ({"properties": {"OBJECTID": 12}}, "12"),
        ({"id": "", "properties": {"id": "a", "OBJECTID": 12}}, "a"),
        ({"properties": {}}, None),
        ({}, None),
        ({"id": "x", "properties": ["not", "an", "object"]}, "x"),
    ],
)
def test_the_id_is_the_features_own_or_a_property(
    feature: dict[str, object], expected: str | None
) -> None:
    assert perimeter_attributes(feature).id == expected


@pytest.mark.parametrize(
    ("props", "expected"),
    [
        ({"area": "160"}, 160.0),
        ({"area": "", "area_ha": "7.5"}, 7.5),
        ({"AREA": 3}, 3.0),
        ({"area": "n/a"}, None),
        ({"area": [1]}, None),
        ({}, None),
    ],
)
def test_an_unreadable_area_is_none(props: dict[str, object], expected: float | None) -> None:
    assert perimeter_attributes({"properties": props}).area_ha == expected


def test_an_unreadable_date_leaves_the_other_attributes() -> None:
    attributes = perimeter_attributes({"id": "a", "properties": {"initialdate": "soon"}})
    assert attributes.fire_date is None
    assert attributes.id == "a"


MODIS = (FIXTURES / "modis_ba_poly.geojson").read_bytes()
FROM, TO = date(2000, 1, 1), date(2030, 1, 1)


def modis_features() -> list[dict[str, Any]]:
    """A real answer of `ms:modis.ba.poly` (2026-11-28): the five fires EFFIS
    assigns to Matera, and one of Miglionico."""
    return parse_perimeters(MODIS, start=FROM, end=TO).features


def test_the_richer_layer_lives_at_effis_not_gwis() -> None:
    assert EFFIS_WFS_URL.endswith("/effis")
    assert MODIS_LAYER == "ms:modis.ba.poly"
    params = perimeters_params(BBOX, layer=MODIS_LAYER)
    assert params["typename"] == "ms:modis.ba.poly"


def test_the_richer_layer_names_the_place_and_what_burnt() -> None:
    fire = perimeter_attributes(modis_features()[1])
    assert fire == PerimeterAttributes(
        id="42420",
        fire_date=date(2020, 8, 23),
        area_ha=129.0,
        country="IT",
        province="Matera",
        municipality="Matera",
        final_date=date(2020, 8, 23),
        last_update=date(2022, 1, 26),
        land_cover=fire.land_cover,
        natura2000_pct=0.0,
    )
    assert set(fire.land_cover) == set(LAND_COVER_FIELDS.values())
    assert fire.land_cover["transitional"] == pytest.approx(49.23, abs=0.01)
    assert sum(fire.land_cover.values()) == pytest.approx(100.0, abs=0.01)


def test_the_poorer_layer_leaves_those_attributes_empty() -> None:
    fire = perimeter_attributes(parse_perimeters(BODY, start=FROM, end=TO).features[0])
    assert fire.municipality is None
    assert fire.last_update is None
    assert fire.land_cover == {}
    assert fire.natura2000_pct is None
    assert fire.final_date == date(2012, 6, 18)


def test_an_unreadable_share_or_day_is_left_out() -> None:
    fire = perimeter_attributes(
        {"properties": {"BROADLEA": "n/a", "CONIFER": "", "MIXED": "12.5", "LASTUPDATE": "soon"}}
    )
    assert fire.land_cover == {"mixed_forest": 12.5}
    assert fire.last_update is None


def test_the_fires_of_a_municipality() -> None:
    features = modis_features()
    matera = in_municipality(features, "  matera ")
    assert len(matera) == 5
    assert in_municipality(features, "Mate") == []
    assert in_municipality(parse_perimeters(BODY, start=FROM, end=TO).features, "Matera") == []


def test_fires_and_hectares_per_year() -> None:
    totals = burnt_by_year(in_municipality(modis_features(), "Matera"))
    assert totals == {
        2020: YearTotal(fires=1, area_ha=129.0),
        2023: YearTotal(fires=1, area_ha=160.0),
        2024: YearTotal(fires=1, area_ha=16.0),
        2026: YearTotal(fires=2, area_ha=116.0),
    }
    assert 2021 not in totals


def test_an_undated_fire_is_in_no_year_and_an_unmeasured_one_counts() -> None:
    features = [
        {"properties": {"FIREDATE": "2024-08-15", "AREA_HA": "n/a"}},
        {"properties": {"AREA_HA": "40"}},
    ]
    assert burnt_by_year(features) == {2024: YearTotal(fires=1, area_ha=0.0)}


def test_a_filter_by_name_goes_without_a_bbox() -> None:
    """`bbox` and `filter` together kill the connection; `filter` alone works."""
    params = where_params({"COMMUNE": "Matera"})
    assert "bbox" not in params
    assert params["typename"] == "ms:modis.ba.poly"
    assert params["filter"] == (
        "<Filter><PropertyIsEqualTo><PropertyName>COMMUNE</PropertyName>"
        "<Literal>Matera</Literal></PropertyIsEqualTo></Filter>"
    )
    both = where_params({"COMMUNE": "Matera", "COUNTRY": "IT"})["filter"]
    assert both.startswith("<Filter><And>") and both.count("PropertyIsEqualTo>") == 4


def test_a_value_is_escaped_or_the_server_answers_502() -> None:
    literal = where_params({"COMMUNE": "Reggio nell'Emilia & <co>"})["filter"]
    assert "<Literal>Reggio nell'Emilia &amp; &lt;co&gt;</Literal>" in literal
    with pytest.raises(ValueError, match="at least one property"):
        where_params({})


def test_fetch_where_sends_the_filter_to_effis() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url).startswith(EFFIS_WFS_URL)
        assert "COMMUNE" in request.url.params["filter"]
        return httpx.Response(200, content=MODIS)

    async def call() -> Perimeters:
        async with _client(httpx.MockTransport(handler)) as client:
            return await fetch_where(client, {"COMMUNE": "Matera"}, start=date(2023, 1, 1))

    result = asyncio.run(call())
    assert result.fetched == 6
    assert len(result.features) == 4
