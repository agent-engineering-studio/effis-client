"""Are the numbers of a text in the facts?"""

from __future__ import annotations

from effis_client import check_text, numbers

FACTS = {
    "fires": 5,
    "area_ha": 421.0,
    "years": [{"year": 2020, "fires": 1, "area_ha": 129.04}],
    "largest": {"day": "2023-08-25", "area_ha": 3455.0},
    "trust": {"under_30_ha_share": 0.368, "ok": True, "p90": None},
}


def test_numbers_are_read_as_written() -> None:
    text = "In 2020, 3,455 ha on the 25th; layer mf010, 0.368 of them."
    assert numbers(text) == ["2020", "3,455", "25", "0.368"]


def test_a_text_that_quotes_the_facts_passes() -> None:
    text = "Matera had 5 fires and 421 ha. The largest, on 25 August 2023, burnt 3,455.0 ha."
    assert check_text(text, FACTS) == []


def test_a_number_matches_at_the_decimals_it_is_written_with() -> None:
    assert check_text("129 ha", FACTS) == []
    assert check_text("129.0 ha", FACTS) == []
    assert check_text("130 ha", FACTS) == ["130"]
    assert check_text("129.1 ha", FACTS) == ["129.1"]


def test_an_invented_number_is_named() -> None:
    assert check_text("About 600 ha burnt in 12 fires.", FACTS) == ["600", "12"]


def test_true_and_none_are_not_numbers() -> None:
    assert check_text("1 fire", {"ok": True, "none": None}) == ["1"]


def test_a_zero_is_only_an_exact_zero() -> None:
    """0.368 rounds to 0, but "0 ha" is a claim the facts do not make."""
    assert check_text("0 ha burnt", FACTS) == ["0"]
    assert check_text("0 ha burnt", {"area_ha": 0.0}) == []
    assert check_text("the FWI is 0", {"fwi": None, "day": "2026-12-01"}) == ["0"]
